"""Keep displayed dungeon difficulty in sync with native admission."""
import struct


def visible_permissions(body, gm_enabled, saved_permissions=None):
    """Adjust only valid native permission rows; leave earned save data alone.

    The client initially offers King difficulty for GM accounts. A later
    first-clear notice can contain an earned Adventure unlock, overwriting
    that display despite native admission still allowing all GM difficulties.
    For regular accounts, an older update cannot hide a tier the character
    already earned and saved.
    """
    if (not gm_enabled and not saved_permissions) or len(body) < 2:
        return body
    count, = struct.unpack_from('<H', body)
    end = 2 + count * 3
    if end > len(body):
        return body
    adjusted = bytearray(body)
    for offset in range(2, end, 3):
        dungeon, difficulty = struct.unpack_from('<HB', body, offset)
        if not dungeon or difficulty > 3:
            return body
        earned = 3 if gm_enabled else saved_permissions.get(dungeon)
        if isinstance(earned, int) and difficulty < earned <= 3:
            adjusted[offset + 2] = earned
    return bytes(adjusted)
