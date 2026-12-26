"""A player without a game, for the tests: makes a character, enters the world and stays there.

The lobby part is LandSandBoat's own headless client, and the cipher's tables come from the server's source, both as
they are in the package. This file adds the packets that the game keeps sending. No game files are involved.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import threading
import time

HEAD = 28


class Cipher:
    """src/common/blowfish.cpp, only the direction that a client needs."""
    def __init__(self, source, key):
        table = re.search(r'subkey\[4168\] = \{(.*?)\};', (source / 'src/common/blowfish.cpp').read_text(), re.S)[1]
        table = bytes(int(value, 16) for value in re.findall(r'0x[0-9a-fA-F]{2}', table))
        self.p, self.s = list(struct.unpack('<18I', table[:72])), list(struct.unpack('<1024I', table[72:]))
        signed = [byte - 256 if byte > 127 else byte for byte in key]
        for index in range(18):
            word = 0
            for part in range(4):
                word = (word << 8 | signed[(index * 4 + part) % len(key)]) & 0xffffffff
            self.p[index] ^= word
        left = right = 0
        for target, count in ((self.p, 18), (self.s, 1024)):
            for index in range(0, count, 2):
                left, right = self.pair(left, right)
                target[index], target[index + 1] = left, right

    def pair(self, left, right):
        s = self.s
        for index in range(16):
            left ^= self.p[index]
            mixed = ((s[256 + (left >> 8 & 255)] & 1 ^ 32) + (s[768 + (left >> 24)] & 1 ^ 32) + s[512 + (left >> 16 & 255)] + s[left & 255]) & 0xffffffff
            left, right = mixed ^ right, left
        return right ^ self.p[17], left ^ self.p[16]

    def encrypt(self, data):
        words = struct.unpack(f'<{len(data) // 4}I', data)
        return b''.join(struct.pack('<2I', *self.pair(words[index], words[index + 1])) for index in range(0, len(words), 2))


def database(data, through=()):
    """Questions to the running world's database, with the client program from the runtime. Outside of the sandboxes,
    `through` is the command that leads into one: [<folder>/lsb, 'shell', 'launcher']."""
    data = Path(data)
    generation = data / 'world/state/generations' / json.loads((data / 'world/state/active.json').read_text())['current']
    secret = json.loads((generation / 'database-credentials.json').read_text())['game']
    name = json.loads((generation / 'deployment.json').read_text())['database']

    def ask(statement):
        answer = subprocess.run([*through, 'env', 'MYSQL_PWD=' + secret, 'mariadb', '--no-defaults', '-ulsb', '--socket=/data/world/run/mysql.sock', name, '-N', '-B', '-e', statement],
                                capture_output=True, text=True)
        if answer.returncode:
            raise RuntimeError(answer.stderr)
        return [line.split('\t') for line in answer.stdout.splitlines()]
    return ask


class Made(Exception):
    pass


class Player:
    def __init__(self, source, account, password, ask, name='Testa', period=.4):
        self.source, self.account, self.password, self.ask, self.name, self.period = Path(source), account, password, ask, name, period
        self.number, self.received, self.stop = 1, 0, threading.Event()

    def enter(self):
        """Sign in; a new account gets its character first."""
        for _ in range(2):
            try:
                self.sign_in()
                break
            except Made:
                time.sleep(1)
        self.client.stop_map_listener()
        self.socket, self.server = self.client.map_sock, self.client.map_server
        end = time.monotonic() + 40
        while not (key := self.key()):
            if time.monotonic() > end:
                raise RuntimeError('The world has no session for the character')
            time.sleep(.2)
        digest = bytearray(hashlib.md5(key).digest())
        if 0 in digest:
            digest[digest.index(0):] = bytes(16 - digest.index(0))
        self.cipher = Cipher(self.source, bytes(digest))
        # The map server can hear about the new session a moment after the first packet arrives, so ask again.
        while not self.received:
            if time.monotonic() > end:
                raise RuntimeError('The map server does not answer')
            self.socket.sendto(self.first_packet(), self.server)
            time.sleep(.5)
            self.drain()
        self.number = 100

    def sign_in(self):
        if str(self.source / 'tools') not in sys.path:
            sys.path.insert(0, str(self.source / 'tools'))
        from headlessxi import hxiclient
        self.packets, name = hxiclient.packets, self.name

        class Client(hxiclient.HXIClient):
            char_name = ''

            def lobby_view_0x24(self):   # the list of characters is here, and nothing is chosen yet
                if self.char_name:
                    return
                for command, fill in ((0x22, lambda data: data.__setitem__(slice(32, 32 + len(name)), name.encode())),
                                      (0x21, lambda data: [data.__setitem__(place, value) for place, value in ((48, 1), (50, 1), (54, 2), (57, 1), (60, 3))])):
                    data = bytearray(128)   # a human warrior from Windurst
                    struct.pack_into('<I', data, 0, len(data))
                    data[8], data[12:12 + len(self.sessionHash)] = command, self.sessionHash.encode('latin-1')
                    fill(data)
                    self.lobbyview_sock.sendall(data)
                    answer = self.lobbyview_sock.recv(256)
                    if len(answer) < 9 or answer[8] != 3:
                        raise RuntimeError(f'The world did not accept the character: {answer.hex()}')
                self.lobbyview_sock.close()
                self.lobbydata_sock.close()
                raise Made
        before = os.getcwd()
        os.chdir(self.source)   # it reads the expected client version from there
        try:
            with open(os.devnull, 'w') as quiet, contextlib.redirect_stdout(quiet):
                self.client = Client(self.account, self.password, '127.0.0.1')
                self.client.login()
        finally:
            os.chdir(before)

    def key(self):
        rows = self.ask(f'SELECT HEX(session_key) FROM accounts_sessions WHERE charid={self.client.char_id}')
        return bytes.fromhex(rows[0][0]) if rows else b''

    def there(self):
        return bool(self.ask(f'SELECT 1 FROM accounts_sessions WHERE charid={self.client.char_id}'))

    def first_packet(self):
        """The game's unencrypted zone-in packet. The server checks its one-byte sum, which the headless client leaves out."""
        packet = self.packets.to_map_0a(self.client.char_id)
        packet[HEAD + 4] = sum(packet[HEAD + 8:HEAD + 92]) & 0xff
        packet[-16:] = hashlib.md5(packet[HEAD:-16]).digest()
        return bytes(packet)

    def beat(self):
        """An empty, correctly formed packet: I am still here."""
        self.number += 1
        body = b'\x01' + bytes(7)
        self.socket.sendto(struct.pack('<H', self.number & 0xffff).ljust(HEAD, b'\0') + self.cipher.encrypt(body + hashlib.md5(body).digest()), self.server)

    def drain(self):
        while True:
            try:
                self.received += bool(self.socket.recv(8192))
            except (BlockingIOError, ConnectionError, socket.timeout):
                return

    def stay(self):
        """Keep the character in the world until leave()."""
        def beats():
            while not self.stop.is_set():
                self.beat()
                time.sleep(self.period)
                self.drain()
        threading.Thread(target=beats, daemon=True).start()

    def leave(self):
        self.stop.set()
