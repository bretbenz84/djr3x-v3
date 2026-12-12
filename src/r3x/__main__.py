import argparse
import json
import os
from pathlib import Path
import sys
import sqlite3
from dataclasses import replace

from .app import App
from .settings import Settings
from .contracts import ProviderFailure

# V2 supervisor contract: a controller exiting with this code had a wedged microphone
# (still silent after one in-process reopen) and is relaunched rather than left off.
MIC_WEDGE_EXIT_CODE = 86


def main() -> int:
    if len(sys.argv)>1 and sys.argv[1]=='operator':
        from .operator_cli import main as operator_main
        try:
            return operator_main(sys.argv[2:],Path(__file__).resolve().parents[2])
        except (ValueError,OSError,ProviderFailure,ImportError) as exc:
            print(json.dumps({'outcome':'failed','reason':str(exc) if isinstance(exc,(ValueError,ProviderFailure)) else type(exc).__name__}),file=sys.stderr)
            return 1
    if len(sys.argv)>1 and sys.argv[1]=="profiles":
        from .management import main as manage
        from .settings import ScratchPaths
        try:
            return manage(sys.argv[2:],ScratchPaths.for_project(Path(__file__).resolve().parents[2]))
        except (ValueError,OSError,ProviderFailure,sqlite3.Error) as exc:
            print(json.dumps({"outcome":"failed","error_type":type(exc).__name__,
                              "reason":str(exc) if isinstance(exc,(ValueError,ProviderFailure)) else None}),file=sys.stderr)
            return 1
    if len(sys.argv)>1 and sys.argv[1]=="rex":
        # The owner's review of Rex's tastes, rapport and daily reflection (docs/REX_PREFERENCES_PLAN.md).
        from .rex_review import main as review
        from .settings import ScratchPaths
        try:
            project = Path(__file__).resolve().parents[2]
            config_path = project / "local/settings.toml"
            return review(sys.argv[2:],ScratchPaths.for_project(project),
                          Settings.load(config_path) if config_path.exists() else Settings())
        except (ValueError,OSError,ProviderFailure,sqlite3.Error) as exc:
            print(json.dumps({"outcome":"failed","error_type":type(exc).__name__,
                              "reason":str(exc) if isinstance(exc,(ValueError,ProviderFailure)) else None}),file=sys.stderr)
            return 1
    parser = argparse.ArgumentParser(description="DJ-R3X voice-core experiment")
    parser.add_argument("command", choices=("doctor", "boot", "live", "scenario", "report", "replay", "push-setup", "push-test",
                                            "telepresence", "telepresence-setup", "house"))
    parser.add_argument("artifact", nargs="?", type=Path)
    parser.add_argument("--profile", choices=("dev-mac",), default=None)
    parser.add_argument("--config", type=Path, help="Explicit TOML settings file")
    parser.add_argument("--camera",action="store_true",help="Explicitly enable the configured camera for live or telepresence mode")
    parser.add_argument("--gui",action="store_true",help="Open the dashboard window for live mode (needs PySide6)")
    parser.add_argument("--record-evaluation",action="store_true",help="Explicitly retain live captures for later human labeling")
    parser.add_argument("--brain",action="store_true",help="Enable paid hosted language inference during saved-audio replay")
    parser.add_argument("--oracle-segments",action="store_true",help="Use human timing labels for encoder diagnostics, not production accuracy")
    args = parser.parse_args()
    app = None
    exit_code = 1   # How a retained-worker exit ends: the wedge code when the microphone stalled.
    try:
        # Package is installed editable in this checkout's dedicated environment.
        project = Path(__file__).resolve().parents[2]
        if not (project / "pyproject.toml").is_file():
            raise ValueError("This slice requires an editable checkout installation")
        config_path = args.config or project / "local/settings.toml"
        settings = Settings.load(config_path) if args.config or config_path.exists() else Settings()
        if args.profile is not None:
            settings = replace(settings, profile=args.profile)
        if args.camera and args.command=="telepresence" and not args.record_evaluation:
            settings = replace(settings,camera_enabled=True)
        elif args.camera or args.record_evaluation:
            if args.command!="live":
                raise ValueError("CameraAndRecordingFlagsRequireLive")
            settings = replace(settings,camera_enabled=args.camera or settings.camera_enabled,
                               record_evaluation=args.record_evaluation or settings.record_evaluation)
        if args.gui and args.command!="live":
            raise ValueError("GuiFlagRequiresLive")
        if (args.brain or args.oracle_segments) and args.command!="replay":
            raise ValueError("ReplayFlagsRequireReplay")
        if args.command=="replay":
            if args.artifact is None:
                parser.error("replay requires a reviewed manifest")
            from .replay import run
            from .settings import ScratchPaths
            paths = ScratchPaths.for_project(project)
            paths.prepare()
            return 0 if run(args.artifact.resolve(),paths.root,settings,args.brain,args.oracle_segments) else 1
        if args.command in {"scenario", "report"}:
            if args.artifact is None:
                parser.error("scenario/report requires a file path")
            if args.command == "scenario":
                from .scenario import run
                return 0 if run(args.artifact) else 1
            from .trace import report
            print(json.dumps(report(args.artifact), indent=2))
            return 0
        if args.command == "telepresence":
            # A call with no models (docs/TELEPRESENCE_PLAN.md): room audio and video out, the owner's voice in.
            from .telepresence.program import run as telepresence
            return telepresence(settings, project)
        if args.command == "telepresence-setup":
            from .telepresence.program import setup
            from .settings import ScratchPaths
            paths = ScratchPaths.for_project(project)
            paths.prepare()
            print(setup(paths.root))
            return 0
        if args.command == "push-setup":
            # Sentry mode's phone alerts: a private ntfy topic name, made once and kept in local/secrets.toml.
            from .push import new_topic, valid_topic
            from .settings import ScratchPaths, Secrets
            root = ScratchPaths.for_project(project).root
            topic = Secrets.load(root).ntfy_topic
            if not topic:
                topic = new_topic()
                path = root / "secrets.toml"
                existing = path.read_text() if path.exists() else ""
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(("" if not existing or existing.endswith("\n") else "\n") + f'ntfy_topic = "{topic}"\n')
                path.chmod(0o600)
            elif not valid_topic(topic):
                print(json.dumps({"outcome": "failed", "reason": "ntfy_topic in local/secrets.toml is not 12-64 letters, "
                                  "digits, - or _"}), file=sys.stderr)
                return 1
            print(f"Subscribe to this topic in the ntfy app (server ntfy.sh): {topic}")
            print("Then send a test: .venv/bin/python -m r3x push-test")
            return 0
        if args.command == "push-test":
            # Sentry mode's phone alert, sent once by hand to check the ntfy setup (docs/SENTRY_MODE.md).
            from .push import Push, valid_topic
            from .settings import ScratchPaths, Secrets
            topic = Secrets.load(ScratchPaths.for_project(project).root).ntfy_topic
            if not valid_topic(topic):
                print(json.dumps({"outcome": "failed", "reason": "Set ntfy_topic in local/secrets.toml "
                                  "(12-64 letters, digits, - or _)"}), file=sys.stderr)
                return 1
            result = Push(topic).send("Rex: test alert", "Sentry mode alerts will arrive here.",
                                      priority="default", tags="robot")
            print(json.dumps(result))
            return 0 if result["outcome"] == "sent" else 1
        if args.command == "house":
            # House devices through Homebridge (docs/HOUSE_DEVICES.md): log in and list what Rex would be
            # offered with what each reads now. Reads only; nothing in the house changes.
            from .house import check_setup
            from .settings import ScratchPaths, Secrets
            secrets = Secrets.load(ScratchPaths.for_project(project).root)
            result = check_setup(settings, secrets.homebridge_username, secrets.homebridge_password)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["outcome"] == "ok" else 1
        app = App(settings, project)
        if args.command == "doctor":
            app.configure_live()
            print(json.dumps(app.doctor(), indent=2))
            return 1 if app.readiness() else 0
        if args.command == "live":
            if args.gui:
                from .gui.app import run as run_dashboard
                success = run_dashboard(app)
            else:
                success = app.live()
            if not success:
                print(json.dumps(app.doctor(), indent=2))
            return 0 if success else 1
        ready = app.start()
        print(json.dumps({"event": "startup", **app.doctor()}, indent=2))
        app.close()
        print(json.dumps({"event": "shutdown", **app.doctor()}, indent=2))
        cleanup_failed = any(r.outcome == "failed" and r.operation in {"cancel", "close"}
                             for r in app.owner.results)
        return 0 if ready and not cleanup_failed else 1
    except (ValueError, OSError, ProviderFailure,sqlite3.Error) as exc:
        print(json.dumps({"outcome": "failed", "error_type": type(exc).__name__,
                          "reason": str(exc) if isinstance(exc, (ProviderFailure,ValueError)) else None}), file=sys.stderr)
        if args.command == "live" and isinstance(exc, ProviderFailure) and str(exc) == "MicrophoneStalled":
            exit_code = MIC_WEDGE_EXIT_CODE
            return MIC_WEDGE_EXIT_CODE   # The supervisor relaunches after a short settle.
        return 1
    finally:
        if app is not None and args.command != "live":
            app.close()
        if app is not None and getattr(app, 'workers_retained', False):
            # A worker that never stopped would hold the exit (October 12 ended in a crash
            # at exit). The hardware is parked and the trace closed (worker_stuck names it).
            sys.stdout.flush(); sys.stderr.flush()
            os._exit(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
