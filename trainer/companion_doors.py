"""Mark server-managed companions in the authenticated party's peer list."""
import struct


PEER_ADDRESSES = 11
PEER_BYTES = 22
FRAME_TAIL = 4
DOOR_ROLES = b'\xf1AradDoor\x01'


def companion_door_roles(body, actor, account, connect):
    """Attach the owning actor and companion mask behind the native peer rows."""
    if not body or not actor or not account:
        return body
    count = body[0]
    end = 1 + count * PEER_BYTES
    if not 1 < count <= 4 or len(body) != end + FRAME_TAIL:
        return body
    peers = [(struct.unpack_from('<H', body, offset)[0], struct.unpack_from('<I', body, offset + 12)[0])
             for offset in range(1, end, PEER_BYTES)]
    if ((actor, account) not in peers or any(not 0 < peer < 65535 or owner == 0 for peer, owner in peers)
            or len({peer for peer, _ in peers}) != count or len({owner for _, owner in peers}) != count):
        return body
    accounts = [owner for _, owner in peers if owner != account]
    placeholders = ','.join('?' for _ in accounts)
    with connect() as db:
        companions = {row[0] for row in db.execute(
            'SELECT a.account_id FROM ai_companion_characters a JOIN characters c '
            'ON c.character_id=a.character_id AND c.account_id=a.account_id '
            f'WHERE a.account_id IN ({placeholders})', accounts)}
    mask = sum(1 << index for index, (_, owner) in enumerate(peers) if owner in companions)
    if not mask:
        return body
    return body[:end] + DOOR_ROLES + struct.pack('<HB', actor, mask) + body[end:]
