"""Keep GM dungeon choices consistent with the native GM admission rule."""
import struct


def visible_permissions(body, gm_enabled):
    """Adjust only valid native permission rows; leave earned save data alone.

    The client initially offers King difficulty for GM accounts. A later
    first-clear notice can contain an earned Adventure unlock, overwriting
    that display despite native admission still allowing all GM difficulties.
    Non-GM accounts retain the original progression and rank requirements.
    """
    if not gm_enabled or len(body) < 2:
        return body
    count, = struct.unpack_from('<H', body)
    end = 2 + count * 3
    if end > len(body):
        return body
    for offset in range(2, end, 3):
        dungeon, difficulty = struct.unpack_from('<HB', body, offset)
        if not dungeon or difficulty > 3:
            return body
    adjusted = bytearray(body)
    for offset in range(4, end, 3):
        adjusted[offset] = 3
    return bytes(adjusted)
