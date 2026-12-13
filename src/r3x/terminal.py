"""Small live console view; the JSON trace remains the complete evidence record."""


def clean(value):
    # Transcripts/provider text must not inject terminal controls or extra rows.
    return " ".join("".join(c if c.isprintable() else " " for c in str(value)).split())



def settings_text(row):
    """A person changed how much Rex talks or fidgets on his own (conversation_settings)."""
    talk = {'normal': 'talks as usual', 'quiet': 'starts no conversations (he still answers)',
            'silent': 'says nothing until released'}.get(row.get('talk'))
    if talk is None:
        talk = f"starts a line of his own about every {row.get('every_minutes')} minutes"
    motion = row.get('idle_motion') if row.get('idle_motion') in ('lively', 'calm', 'still') else 'usual'
    left = lambda m: f' for about {m} min' if m else ''
    return (f"Rex now {talk}{left(row.get('talk_minutes_left'))}; idle movement {motion}"
            f"{left(row.get('idle_motion_minutes_left'))}.")

def reflection_text(row):
    if row['event'] == 'reflection_started':
        return (f"Reviewing {row['exchanges']} exchanges before exit with {clean(row['model'])} "
                f"(estimated ${row['estimate_usd']:.4f}).")
    if row['event'] == 'reflection_finished':
        result = 'changes saved' if row.get('changed') else 'no changes'
        cost = f" (${row['usd']:.4f})" if 'usd' in row else ''
        return f"Reflection complete{cost}, {result}."
    if row['event'] == 'reflection_failed':
        return 'Reflection failed. An attempted call may still be charged.'
    return 'Reflection skipped. ' + clean(row['reason']).replace('_', ' ') + '.'


class LiveConsole:
    def __call__(self, row):
        event = row["event"]
        message = None
        if event == "starting":
            message = f"Starting Rex… Detailed log: {row['log_path']}"
        elif event == 'servo_lifecycle':
            message = f"Servos {clean(row['kind'])}: {clean(row['status'])} (controller pulses, not joint feedback)."
            if row.get('reason'): message += ' ' + clean(row['reason'])
        elif event == 'startup_notice':
            message = 'Startup notice: '+clean(row['text'])
        elif event == 'startup_notice_delivery' and row['status']=='unavailable':
            message = 'Startup notice could not be spoken: audio output is not ready.'
        elif event in {'reflection_started', 'reflection_finished', 'reflection_skipped', 'reflection_failed'}:
            message = reflection_text(row)
        elif event == 'shutdown_requested':
            message = 'Shutting down Rex normally…'
        elif event == "listening":
            message = "Listening — speak normally. Enter stops a reply; say 'shut down' or type quit + Enter to exit."
        elif event == "visual_opportunity":
            message = "Rex noticed an arrival and is considering a greeting…"
        elif event == "transcript":
            message = f"Heard: {clean(row['original_text'])}"
        elif event == "model_request" and row.get("primary_calls"):
            message = "Rex is thinking…"
        elif event == "speech_generated":
            message = f"Rex (preparing speech): {clean(row['text'])}"
        elif event == "playback_started":
            message = "Speaking…"
        elif event == "delivery":
            if row["status"] == "suppressed":
                return
            if row["status"] == "failed":
                error = row.get("error") or "Unknown failure"
                if error == "ElevenLabsConnectTimeout":
                    detail = "Could not connect to ElevenLabs before the timeout; speech audio was not received."
                else:
                    detail = f"Speech failed: {clean(error)}."
                message = f"ERROR: {detail}"
                if row.get("completed_text"):
                    message += f" Delivered before failure: {clean(row['completed_text'])}"
            elif row["status"] == "interrupted":
                message = "Reply stopped."
            else:
                message = "Reply played."
            if row.get("underruns"):
                message += f" Playback underruns: {row['underruns']}."
        elif event == "turn_done":
            message = "Ready for the next turn."
        elif event == "reply_yielded":
            message = "Still listening — holding the reply while you continue."
        elif event == "reply_suppressed":
            message = "Rex stayed quiet: " + clean(row["reason"]).replace("_", " ")
        elif event == "proactive_invalidated":
            message = "Rex's proactive turn stopped: " + clean(row['reason']).replace('_', ' ')
        elif event == "agency_plan_saved":
            message = ("Rex is improvising: " if row.get('origin') == 'recovery' else
                       "Rex's new goal (" + clean(str(row.get('goal_kind', ''))).replace('_', ' ') + "): ") + clean(row.get('objective', ''))
        elif event == "initiative_quiet":
            message = "Rex will stay quiet until someone asks him to talk again (he still answers questions)."
        elif event == "conversation_settings":
            message = settings_text(row)
        elif event == "conversation_settings_ended":
            message = ("Rex's talking" if row.get('dial') == 'talk' else "Rex's idle movement") + " is back to normal (its time was up)."
        elif event == "reply_cancelled":
            message = "Reply withheld: " + clean(str(row.get('reason', ''))).replace('_', ' ')
        elif event == "audio_input_health":
            level = 'digital silence' if row['peak_dbfs'] is None else f"peak {row['peak_dbfs']:.0f} dBFS"
            message = (f"Microphone ({clean(row['device'])}): {level}; "
                       f"speech detected in {row['speech_frames']}/{row['frames']} frames.")
        elif event == 'capture_gap':
            message = ('Microphone timing gap; interrupted input cleared.' if row.get('utterance_discarded')
                       else 'Microphone timing gap; listening resumed.')
        elif event == 'openai_waiting':
            message = (f"OpenAI unavailable ({clean(row['reason'])}); retrying in {row['retry_in_seconds']} seconds. "
                       + ('Your transcribed speech is retained while Rex stays running.' if row['human_turn']
                          else 'Waiting to try this proactive turn again.'))
        elif event == 'openai_recovered':
            message = 'OpenAI is responding again.'
        elif event == 'transcript_waiting':
            message = 'Transcribed speech is waiting for the conversation worker.'
        elif event == 'input_diagnostic_saved':
            message = 'Raw microphone diagnostic saved: ' + clean(row['path'])
        elif event == "face_learning_saved":
            message = f"Face samples saved ({row['samples']} clear views)."
        elif event == "voice_learning_saved":
            message = f"Voice samples saved ({row['samples']} compatible turns)."
        elif event == "voice_learning_progress":
            message = (f"Voice learning pending: {row['qualifying_turns']}/{row['required_turns']} turns, "
                       f"{row['voiced_seconds']:.1f}/{row['required_voiced_seconds']:g} usable speech seconds. "
                       "Voice profile not saved yet.")
        elif event == "tool_result":
            message = f"Action {clean(row.get('name', ''))}: {clean(row.get('outcome', ''))}"
        elif event == "cancel":
            message = "Stopping current reply…"
        elif event == "shutdown":
            message = "Rex stopped."
            failures = [r for r in row.get("report", {}).get("results", [])
                        if r.get("outcome") == "failed" and r.get("operation") in {"cancel", "close"}]
            if failures:
                message += " Cleanup error; see detailed log."
        elif event.endswith("_failed") or event in {"worker_stuck", "input_overflow", "capture_gap"}:
            details = row.get("reason") or row.get("error_type") or row.get("capability") or "See detailed log."
            message = f"ERROR: {event.replace('_', ' ')} — {clean(details)}"
        elif event in {"turn_rejected", "transcript_rejected"}:
            message = f"Input skipped: {clean(row.get('reason', 'untrusted transcript'))}"
        if message:
            print(message, flush=True)
