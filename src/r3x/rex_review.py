"""The owner's view of Rex's tastes, his rapport with people and the daily reflection, while Rex is off.

    python -m r3x rex opinions                     every taste: where it came from, its evidence, its history
    python -m r3x rex set-opinion "camping" --stance dislike --interest moderate --view "..."
    python -m r3x rex remove-opinion "camping"     gone for good; reflection may not bring it back
    python -m r3x rex pin "railways"               reflection leaves a pinned taste alone (unpin undoes it)
    python -m r3x rex rapport                      how things stand with each person, and who he means to win over
    python -m r3x rex reset-rapport PERSON_ID      wipe the impression of one person
    python -m r3x rex win-over PERSON_ID --way-in "ask about the boat"
    python -m r3x rex drop-goal GOAL_ID
    python -m r3x rex evidence                     how much saved conversation could support rapport, per person
    python -m r3x rex runs                         the reflection's attempts and what they cost
    python -m r3x rex reflect --dry-run            what the next review would be and its estimated cost
    python -m r3x rex reflect                      one review now (paid; needs reflection_enabled)

docs/REX_PREFERENCES_PLAN.md, stage 6. Every change goes through the same functions the live state owner
uses; the live lease keeps this from running beside Rex. Person ids come from `python -m r3x profiles list`.
"""
import argparse
import json
import time

from .lease import LiveLease
from .memory import Memory
from . import preferences, rapport, reflection


def main(argv, paths, settings=None):
    parser = argparse.ArgumentParser(prog='r3x rex')
    commands = parser.add_subparsers(dest='action', required=True)
    for name in ('opinions', 'rapport', 'evidence', 'runs'):
        commands.add_parser(name)
    opinion = commands.add_parser('set-opinion')
    opinion.add_argument('topic')
    opinion.add_argument('--stance', choices=preferences.STANCES, required=True)
    opinion.add_argument('--interest', choices=preferences.INTERESTS, required=True)
    opinion.add_argument('--view', required=True, help='His point of view in a sentence, not a line to say')
    opinion.add_argument('--alias', action='append', default=[], help='Another word or phrase people use for it')
    for name in ('remove-opinion', 'pin', 'unpin'):
        commands.add_parser(name).add_argument('topic')
    commands.add_parser('reset-rapport').add_argument('person_id')
    goal = commands.add_parser('win-over')
    goal.add_argument('person_id')
    goal.add_argument('--way-in', default='', help='A private idea for how to engage them')
    commands.add_parser('drop-goal').add_argument('goal_id')
    reflect = commands.add_parser('reflect')
    reflect.add_argument('--dry-run', action='store_true', help='Show the next review and its estimated cost; call nobody')
    args = parser.parse_args(argv)
    paths.prepare()
    lease = LiveLease(paths.root / 'sessions/live.lock')
    lease.acquire()
    memory = Memory(paths.root / 'core.sqlite3')
    try:
        memory.start()
        now = time.time()

        def write(change):
            with memory.transaction() as conn:
                result = change(conn)
                memory.advance(conn)
            return result

        if args.action == 'opinions':
            result = preferences.listing(memory, now)
        elif args.action == 'set-opinion':
            key = write(lambda conn: preferences.owner_set(conn, args.topic, args.stance, args.interest, args.view,
                                                           now, args.alias))
            result = {'saved': key, 'pinned': True}
        elif args.action == 'remove-opinion':
            result = {'removed': write(lambda conn: preferences.owner_remove(conn, args.topic, now))}
        elif args.action in ('pin', 'unpin'):
            result = {'topic': write(lambda conn: preferences.owner_pin(conn, args.topic, args.action == 'pin')),
                      'pinned': args.action == 'pin'}
        elif args.action == 'rapport':
            result = rapport.listing(memory, now)
        elif args.action == 'reset-rapport':
            result = {'person_id': args.person_id,
                      'reset': write(lambda conn: rapport.owner_reset(conn, args.person_id))}
        elif args.action == 'win-over':
            result = {'goal_id': write(lambda conn: rapport.owner_goal(conn, args.person_id, args.way_in, now))}
        elif args.action == 'drop-goal':
            result = {'goal_id': args.goal_id, 'dropped': write(lambda conn: rapport.owner_drop_goal(conn, args.goal_id))}
        elif args.action == 'evidence':
            result = rapport.evidence_report(memory)
        elif args.action == 'runs':
            result = {'spent_this_month_usd': round(reflection.spent_this_month(memory, now), 4),
                      'runs': reflection.runs(memory)}
        else:
            result = _reflect(memory, paths, settings, args.dry_run)
        print(json.dumps(result, indent=2))
        return 0
    finally:
        memory.close()
        lease.close()


def _reflect(memory, paths, settings, dry_run):
    from .adapters import claude as hosted_models
    from .settings import Secrets, Settings
    settings = settings or Settings()
    if not dry_run and not settings.reflection_enabled:
        raise ValueError('ReflectionIsOff')    # Paid: the owner turns it on in settings first.
    reflector = hosted_models.reflector(settings, Secrets.load(paths.root))
    review = reflection.Reflection(reflection.StoreOwner(memory, time.time), reflector, settings.reflection_monthly_usd)
    if dry_run:
        planned = review.plan()
        chosen = planned.pop('chosen', None)
        planned.pop('payload', None)
        if chosen:
            planned.update(about=chosen['name'], exchanges=len(chosen['exchanges']),
                           count_for_rapport=sum(1 for e in chosen['exchanges'] if e['counts_for_rapport']))
        return {**planned, 'called_the_model': False}
    reflector.start()
    try:
        done = review.run()
    finally:
        reflector.close()
    done.pop('chosen', None)
    done.pop('payload', None)
    return done
