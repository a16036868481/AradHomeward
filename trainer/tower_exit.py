"""Hold Death Tower exit selections until native settlement accepts them."""

EXIT_ACTION = 75
TOWER_LOAD = {154, 155}
RANKING = 156
REWARDS = 157
EXIT_READY = 158


class TowerExit:
    def __init__(self):
        self.reset()

    def reset(self, active=False):
        self.active = active
        self.waiting = False
        self.ready = False
        self.preview = self.confirmation = None

    def defer(self, action):
        if not self.waiting or len(action) != 2 or action[0] not in (1, 2) or action[1] > 2:
            return False
        # Pointer movement may select another button before the first click.
        if self.confirmation is None:
            if action[0] == 1:
                self.confirmation = action
            else:
                self.preview = action
        return True

    def observe(self, opcode, body):
        if not self.active:
            return ()
        if opcode in (RANKING, REWARDS) and not self.ready:
            self.waiting = True
        if opcode != EXIT_READY or len(body) != 5 or body[0] not in (0, 1):
            return ()
        self.waiting = False
        self.ready = True
        deferred = tuple(action for action in (self.preview, self.confirmation) if action is not None)
        self.preview = self.confirmation = None
        return deferred
