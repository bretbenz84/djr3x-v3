"""A director that always takes the plan's next idea at the first lull, for checks about carrying a plan out.

When he acts, and what he picks, is checked with the real one in tests/test_director.py."""
from r3x.director import Director, Move


class PlanFirst(Director):
    def tick(self, now, quiet, **scene):
        self.joke = None
        return 'act'

    def choose(self, moves, now):
        # Without a plan: one plain remark, as the real one would find something to do.
        return next((m for m in moves if m.kind == 'aim'), Move('favor', 'Do one small thing that fits the moment.'))


def plan_first(state):
    state.director = PlanFirst(state.trace, state.present)
    return state


__all__ = ['Move', 'PlanFirst', 'plan_first']
