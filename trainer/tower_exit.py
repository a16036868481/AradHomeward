"""Hold Death Tower exit selections until native settlement accepts them."""

import time


EXIT_ACTION = 75
TOWER_LOAD = {154, 155}
RANKING = 156
REWARDS = 157
EXIT_READY = 158


class TowerExit:
    # Bound how long the bridge can swallow selections when the native
    # readiness notice is lost. A timeout never synthesizes a selection.
    MAX_WAIT = 15.0

    def __init__(self):
        self.generation = 0
        self.reset()

    def reset(self, active=False):
        self.generation += 1
        self.deadline = None
        self.active = active
        self.waiting = False
        self.ready = False
        self.preview = self.confirmation = None

    def expire(self):
        if self.waiting and self.deadline is not None and time.monotonic() >= self.deadline:
            self.reset()

    def defer(self, action):
        self.expire()
        if not self.waiting or len(action) != 2 or action[0] not in (1, 2) or action[1] > 2:
            return False
        # Pointer movement may select another button before the first click.
        if self.confirmation is None:
            if action[0] == 1:
                if self.preview and self.preview[1] != action[1]:
                    self.preview = None
                self.confirmation = action
            else:
                self.preview = action
        return True

    def observe(self, opcode, body):
        self.expire()
        if not self.active:
            return ()
        if opcode in (RANKING, REWARDS) and not self.ready:
            if not self.waiting:
                self.deadline = time.monotonic() + self.MAX_WAIT
            self.waiting = True
        if opcode != EXIT_READY or len(body) != 5 or body[0] not in (0, 1):
            return ()
        self.waiting = False
        self.ready = True
        deferred = tuple(action for action in (self.preview, self.confirmation) if action is not None)
        self.preview = self.confirmation = None
        return deferred
