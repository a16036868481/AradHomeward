# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see LICENSE.txt and retained third-party notices.
"""Run a LAN guest connection with local sockets for the native game client."""
import asyncio
from contextlib import suppress
import ctypes
from ctypes import wintypes
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import socket
import sqlite3
import ssl
import struct
import sys

from bridge import forward_until_closed
from input_scene import InputScene
from lan_network import IP_UNICAST_IF, has_room_route, room_interfaces
from lan_room import (
    GAME_PORT, HANDSHAKE_TIMEOUT, HEARTBEAT_INTERVAL, HEARTBEAT_PING, HEARTBEAT_PONG,
    HEARTBEAT_TIMEOUT, HELLO_LIMIT, LOOPBACK, PROTOCOL, TRAINER_TIMEOUT, DatagramQueue,
    RoomError, SAVE_ACK, SAVE_CLOSE, SCENE_BYTES, client_build, close_writer, copy_stream, parse_invitation,
    read_message, receive_datagrams, send_datagrams, write_message,
)
from lan_save import HomeSave, SAVE_TIMEOUT, SaveError, read_save, snapshot_hash, write_save
from local_profiles import LAN_PLAYER_KEY_PATH, ROOT, ProfileStore, account_name
from runtime_compat import TLS_STREAM_OPTIONS, timeout, to_thread


def player_identity(root, name):
    try:
        store = ProfileStore(root)
        key = store.lan_player_key()
        if key is None:
            path = store.root / LAN_PLAYER_KEY_PATH
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open('xb') as output:
                    output.write(secrets.token_bytes(32))
            except FileExistsError:
                pass
            key = store.lan_player_key()
    except ValueError as error:
        raise RoomError('lan_guest_account_error') from error
    return hmac.digest(key, name.encode('utf-8'), 'sha256').hex()


class GuestDatagrams(asyncio.DatagramProtocol):
    def __init__(self, guest, port):
        self.guest, self.port = guest, port
        self.flows = {}

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, address):
        if self.guest.closing:
            return
        entry = self.flows.pop(address, None)
        if entry is None:
            if len(self.flows) >= 6:
                # The game can reopen its UDP socket between channels. Reuse
                # the least recently used tunnel when the source port changes.
                _, oldest = self.flows.pop(next(iter(self.flows)))
                oldest.cancel()
            flow = DatagramQueue()
            task = self.guest.spawn(self.relay(address, flow))
            task.add_done_callback(lambda completed: self.forget(address, completed))
            entry = flow, task
        self.flows[address] = entry
        flow, _ = entry
        flow.datagram_received(data, address)

    def forget(self, address, task):
        entry = self.flows.get(address)
        if entry is not None and entry[1] is task:
            del self.flows[address]

    async def relay(self, address, flow):
        upstream, writer, _ = await self.guest.exchange('udp', port=self.port)
        try:
            await forward_until_closed(send_datagrams(flow.packets, writer),
                                       receive_datagrams(upstream, lambda data: self.transport.sendto(data, address)))
        finally:
            await close_writer(writer)


class GuestConnection:
    def __init__(self, root, invite):
        self.root = root
        self.endpoints, self.invite_key, self.pin = parse_invitation(invite)
        self.room_path = None
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        # The invitation pins this room's ephemeral certificate before sending credentials.
        self.context.check_hostname = False
        self.context.verify_mode = ssl.CERT_NONE
        self.control_reader = self.control_writer = None
        self.ticket = ''
        self.heartbeat = self.closing = False
        self.scene = None
        self.home_save = None
        self.save_lock = asyncio.Lock()
        self.synced_hash = ''
        self.final_saved = False
        self.periodic_save = None
        self.trainer_items = False
        self.tcp_listeners, self.udp_listeners, self.tasks = [], [], set()
        self.tcp_writers = set()

    async def connect(self):
        if self.room_path is not None:
            _, reader, writer = await self.connect_path(self.room_path)
            return reader, writer

        paths = await to_thread(self.available_paths)
        if not paths:
            raise RoomError('lan_no_shared_network')
        attempts = [asyncio.create_task(self.connect_path(path)) for path in paths]
        selected = None
        error = 'lan_unreachable'
        try:
            for attempt in asyncio.as_completed(attempts):
                try:
                    selected = await attempt
                    break
                except RoomError as failure:
                    error = str(failure)
                except (OSError, asyncio.TimeoutError, EOFError):
                    continue
            if selected is None:
                raise RoomError(error)
        finally:
            for task in attempts:
                if not task.done():
                    task.cancel()
            try:
                results = await asyncio.gather(*attempts, return_exceptions=True)
                await asyncio.gather(*(close_writer(result[2]) for result in results
                                       if isinstance(result, tuple) and result is not selected))
            except BaseException:
                if selected is not None:
                    selected[2].close()
                raise
        self.room_path, reader, writer = selected
        return reader, writer

    def available_paths(self):
        interfaces = room_interfaces()
        return [((address, port), interface)
                for address, port in self.endpoints for interface in interfaces
                if has_room_route(interface, address)]

    async def connect_path(self, path):
        (address, port), interface = path
        if not has_room_route(interface, address):
            raise RoomError('lan_no_shared_network')
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        writer = None
        try:
            async with timeout(HANDSHAKE_TIMEOUT):
                if sys.platform == 'win32':
                    client.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack('!I', interface.index))
                client.bind((str(interface.address), 0))
                client.setblocking(False)
                await asyncio.get_running_loop().sock_connect(client, (str(address), port))
                reader, writer = await asyncio.open_connection(
                    sock=client, ssl=self.context, server_hostname=str(address), **TLS_STREAM_OPTIONS)
                cert = writer.get_extra_info('ssl_object').getpeercert(binary_form=True)
                if not hmac.compare_digest(hashlib.sha256(cert).hexdigest(), self.pin):
                    raise RoomError('lan_certificate_changed')
                return path, reader, writer
        except BaseException:
            if writer is None:
                client.close()
            else:
                await close_writer(writer)
            raise

    async def exchange(self, operation, **fields):
        writer = None
        try:
            async with timeout(HANDSHAKE_TIMEOUT + 4):
                reader, writer = await self.connect()
                request = {'v': PROTOCOL, 'op': operation, 'ticket': self.ticket, **fields}
                await write_message(writer, request)
                reply = await self.reply(reader)
            return reader, writer, reply
        except BaseException:
            if writer is not None:
                await close_writer(writer)
            raise

    @staticmethod
    async def reply(reader):
        reply = await read_message(reader)
        if reply.get('ok') is not True:
            error = reply.get('error')
            raise RoomError(error if isinstance(error, str) and error.startswith('lan_') else 'lan_unreachable')
        return reply

    async def join(self, name, character=None):
        operation = 'join'
        if character is not None:
            self.home_save = await to_thread(HomeSave, ProfileStore(self.root), character)
            name = self.home_save.name
            operation = 'join-save'
        try:
            name, identity_name = account_name(name)
        except ValueError:
            raise RoomError('lan_invalid_name') from None
        if self.home_save:
            identity_name = f'\0character/{self.home_save.profile}/{self.home_save.character}'
        player = await to_thread(player_identity, self.root, identity_name)
        self.control_reader, self.control_writer, reply = await self.exchange(
            operation, key=self.invite_key, build=client_build(self.root), player=player, name=name, heartbeat=True,
            inputScene=True)
        if self.home_save:
            transfer = await to_thread(self.home_save.prepare, reply.get('saveHost'))
            await write_save(self.control_writer, transfer)
            reply = await self.reply(self.control_reader)
        self.ticket = reply['ticket']
        self.trainer_items = reply.get('trainerItems') is True
        self.heartbeat = reply.get('heartbeat') is True
        if reply.get('inputScene') is True:
            self.scene = InputScene(self.root)
        tcp, udp = reply['tcp'], reply['udp']
        if (GAME_PORT not in tcp or len(tcp) + len(udp) > 96
                or any(type(port) is not int or not 1 <= port <= 65535 for port in (*tcp, *udp))):
            raise RoomError('lan_incompatible')
        loop = asyncio.get_running_loop()
        try:
            for port in tcp:
                listener = await asyncio.start_server(
                    lambda reader, writer, port=port: self.accept_tcp(reader, writer, port),
                    LOOPBACK, port)
                self.tcp_listeners.append(listener)
            for port in udp:
                transport, _ = await loop.create_datagram_endpoint(
                    lambda port=port: GuestDatagrams(self, port), local_addr=(LOOPBACK, port))
                self.udp_listeners.append(transport)
        except OSError:
            raise RoomError('lan_local_port_busy') from None
        return {'account': reply['account'], 'secret': reply['secret']}

    async def trainer_request(self, action, **fields):
        if self.closing or not self.trainer_items:
            raise RoomError('lan_items_unavailable')
        try:
            reader, writer, result = await self.exchange('trainer', action=action, **fields)
            try:
                if action == 'give':
                    result = await read_message(reader, TRAINER_TIMEOUT)
                    if result.get('ok') is not True:
                        raise RoomError(result.get('error') or 'lan_items_failed')
            finally:
                await close_writer(writer)
        except (OSError, asyncio.TimeoutError, EOFError) as error:
            raise RoomError('lan_items_unconfirmed' if action == 'give' else 'lan_unreachable') from error
        if action == 'give' and result.get('sent') and self.home_save is not None:
            result['syncPending'] = bool(await self.checkpoint())
        return result

    async def checkpoint(self, final=False):
        if self.home_save is None:
            return None
        async with self.save_lock:
            if self.final_saved:
                return None
            result = await self.transfer_checkpoint(final)
            if final and result == 'lan_save_changed':
                result = await self.transfer_checkpoint(True)
            return 'lan_save_pending' if result == 'lan_save_changed' else result

    async def transfer_checkpoint(self, final):
        writer = None
        try:
            reader, writer, reply = await self.exchange('save', known=self.synced_hash, final=final, receipt=True)
            changed = reply.get('changed')
            digest = reply.get('sha256')
            if type(changed) is not bool or not digest:
                raise SaveError('lan_save_invalid')
            if changed:
                state = await read_save(reader)
                if snapshot_hash(state) != digest:
                    raise SaveError('lan_save_invalid')
                await to_thread(self.home_save.apply, state)
                self.synced_hash = digest
            elif digest != self.synced_hash:
                raise SaveError('lan_save_invalid')
            elif final:
                await to_thread(self.home_save.verify)
            if final or changed:
                async with timeout(SAVE_TIMEOUT):
                    writer.write(SAVE_ACK)
                    await writer.drain()
                    # Older hosts only accept the one-byte acknowledgement.
                    if reply.get('receipt') is True:
                        receipt = await self.reply(reader)
                        if receipt.get('saved') != digest:
                            raise SaveError('lan_save_invalid')
            if final:
                # Only a matching receipt proves the host committed this
                # checkpoint. Older hosts still need the recovery visit.
                if reply.get('receipt') is True:
                    await to_thread(self.home_save.finish)
                self.final_saved = True
        except RoomError as error:
            if str(error) in ('lan_save_conflict', 'lan_save_changed'):
                return str(error)
            return 'lan_save_pending'
        except SaveError as error:
            return str(error)
        except (OSError, EOFError, asyncio.TimeoutError, sqlite3.Error, ValueError, KeyError, TypeError, OverflowError):
            return 'lan_save_pending'
        finally:
            if writer is not None:
                await close_writer(writer)
        return None

    async def read_control(self, reader):
        while True:
            data = await reader.read(1)
            if self.scene is None or data not in SCENE_BYTES.values():
                return data
            self.scene.set(next(scene for scene, code in SCENE_BYTES.items() if code == data))

    async def wait_for_room_loss(self):
        reader, writer = self.control_reader, self.control_writer
        try:
            if not self.heartbeat:
                await reader.read(1)
                return
            while True:
                try:
                    # EOF wakes the guest immediately on a graceful room close.
                    value = await asyncio.wait_for(self.read_control(reader), HEARTBEAT_INTERVAL)
                    if value == SAVE_CLOSE:
                        await self.checkpoint(final=True)
                    return
                except asyncio.TimeoutError:
                    pass
                async with timeout(HEARTBEAT_TIMEOUT):
                    writer.write(HEARTBEAT_PING)
                    await writer.drain()
                    response = await self.read_control(reader)
                if response == SAVE_CLOSE:
                    await self.checkpoint(final=True)
                    return
                if response != HEARTBEAT_PONG:
                    return
                # Keep the control socket responsive during a slow transfer or
                # SQLite lock. Skip elapsed ticks instead of queueing saves.
                if (self.home_save is not None and not self.closing and not self.final_saved
                        and not self.save_lock.locked()
                        and (self.periodic_save is None or self.periodic_save.done())):
                    self.periodic_save = self.spawn(self.checkpoint())
        except (OSError, asyncio.TimeoutError, EOFError):
            return
        finally:
            if self.scene:
                self.scene.set('')

    def accept_tcp(self, reader, writer, port):
        if self.closing:
            writer.close()
            return
        self.tcp_writers.add(writer)
        task = self.spawn(self.relay(reader, writer, port))
        task.add_done_callback(lambda _: self.tcp_writers.discard(writer))

    def spawn(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.task_done)
        return task

    def task_done(self, task):
        self.tasks.discard(task)
        if not task.cancelled():
            task.exception()

    async def relay(self, reader, writer, port):
        try:
            upstream, server, _ = await self.exchange('tcp', port=port)
            try:
                await forward_until_closed(copy_stream(reader, server), copy_stream(upstream, writer))
            finally:
                await close_writer(server)
        finally:
            await close_writer(writer)

    async def close(self):
        if self.scene:
            self.scene.set('')
        if self.closing:
            return
        self.closing = True
        for listener in self.tcp_listeners:
            listener.close()
        for transport in self.udp_listeners:
            transport.close()
        if self.control_writer is not None:
            self.control_writer.close()
        for writer in self.tcp_writers:
            writer.close()
        # Cancelling a worker await cannot stop a SQLite transaction which
        # has already started. Join that one bounded operation before exit.
        if self.periodic_save is not None:
            await asyncio.gather(self.periodic_save, return_exceptions=True)
        tasks = tuple(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.control_writer is not None:
            await close_writer(self.control_writer)
        for listener in self.tcp_listeners:
            await listener.wait_closed()


def input_message():
    raw = sys.stdin.buffer.readline(HELLO_LIMIT + 1)
    if not raw or len(raw) > HELLO_LIMIT:
        raise RoomError('lan_unreachable')
    return json.loads(raw)


def output_message(data):
    sys.stdout.buffer.write(json.dumps(data, separators=(',', ':')).encode('ascii') + b'\n')
    sys.stdout.buffer.flush()


async def watch_game(pid, trainer_port):
    """Track the exact client's lifetime even after the launcher closes."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
    kernel.WaitForSingleObject.argtypes = wintypes.HANDLE, wintypes.DWORD
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x101000, False, pid)
    if not handle:
        raise RoomError('lan_game_start_failed')
    marker = ROOT / 'logs' / 'lan-guest-pid.txt'
    trainer_marker = marker.with_name('lan-guest-trainer.txt')
    trainer_value = f'{pid}:{trainer_port}'
    try:
        path = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(path))
        expected = ROOT / 'DNF60_ACT12' / 'ACT12' / 'DNF.exe'
        if not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)) or Path(path.value) != expected:
            raise RoomError('lan_game_start_failed')
        marker.parent.mkdir(exist_ok=True)
        marker.write_text(str(pid), encoding='ascii')
        if trainer_port:
            with suppress(OSError):
                trainer_marker.write_text(trainer_value, encoding='ascii')
        output_message({'ok': True})
        while kernel.WaitForSingleObject(handle, 0) == 258:
            await asyncio.sleep(.5)
    finally:
        with suppress(OSError):
            if trainer_marker.read_text(encoding='ascii') == trainer_value:
                trainer_marker.unlink()
        with suppress(OSError):
            if marker.read_text(encoding='ascii') == str(pid):
                marker.unlink()
        kernel.CloseHandle(handle)


async def watch_session(guest, pid, trainer_port=0):
    game = asyncio.create_task(watch_game(pid, trainer_port))
    room = asyncio.create_task(guest.wait_for_room_loss())
    try:
        await asyncio.wait((game, room), return_when=asyncio.FIRST_COMPLETED)
        if game.done():
            await game
            error = await guest.checkpoint(final=True)
            if error:
                output_message({'event': 'save_pending', 'error': error})
        else:
            await guest.close()
            if not game.done():
                with suppress(OSError):
                    output_message({'event': 'disconnected', 'saved': guest.final_saved})
        await game
    finally:
        room.cancel()
        await asyncio.gather(room, return_exceptions=True)


async def main():
    request = input_message()
    guest = GuestConnection(ROOT, request.get('invite'))
    trainer = None
    try:
        credentials = await guest.join(request.get('name'), request.get('character'))
        if guest.trainer_items:
            try:
                from server import start_room_trainer
                trainer = start_room_trainer(guest, asyncio.get_running_loop())
            except (OSError, ValueError, ImportError):
                # A local editor problem should still allow the game to join.
                trainer = None
        trainer_port = trainer.server_port if trainer else 0
        output_message({'ok': True, 'trainerPort': trainer_port, **credentials})
        credentials.clear()
        process = await to_thread(input_message)
        pid = process.get('pid')
        if type(pid) is not int or not 0 < pid < 2**32:
            raise RoomError('lan_game_start_failed')
        await watch_session(guest, pid, trainer_port)
    finally:
        try:
            await guest.close()
        finally:
            if trainer is not None:
                await to_thread(trainer.shutdown)
                trainer.server_close()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except (RoomError, SaveError) as error:
        with suppress(OSError):
            output_message({'ok': False, 'error': str(error)})
    except (OSError, asyncio.TimeoutError, EOFError, ValueError, KeyError, TypeError, sqlite3.Error):
        with suppress(OSError):
            output_message({'ok': False, 'error': 'lan_unreachable'})
