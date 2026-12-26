"""One game launch's private mailbox with the running map, the same protocol as SquadMenuClient.java.

Only the signed-in account name crosses into the world's run folder. The map ties the launch to the character that
really entered the game and answers nobody else.
"""
import threading
import time
import uuid

from . import store

FOLDER = store.WORLD / 'run/squad-ui'
SILENT = {'map': 'The server did not respond. Check that your character is in the world.'}
SILENT.update(inventory=SILENT['map'], storage=SILENT['map'], guilds=SILENT['map'],
              storage_move='The game did not confirm the move. Check both containers before you try again.')


class Mailbox:
    def __init__(self, account):
        self.account, self.session, self.closed, self.busy = account, uuid.uuid4().hex, False, threading.Lock()

    def begin(self):
        """Before the loader signs in, so that the map can bind this launch."""
        FOLDER.mkdir(parents=True, exist_ok=True)
        store.write(FOLDER / 'session.json', dict(session=self.session, account=self.account))

    def capability(self):
        marker = store.read(FOLDER / 'capability.json')
        return marker if marker.get('protocol') == 1 and marker.get('pid', 0) > 0 else {}

    def features(self):
        features = self.capability().get('features')
        return features if isinstance(features, dict) else {}

    def request(self, action, context, args, wanted=lambda: True):
        with self.busy:   # an outstanding request settles before the next one
            if not wanted():
                raise InterruptedError('The page closed')
            if self.closed:
                raise RuntimeError('This game session ended. Sign in again.')
            if not self.capability():
                raise RuntimeError('The world does not offer the Squadmates menu.')
            if store.read(FOLDER / 'session.json').get('session') != self.session:
                raise RuntimeError('This launch is no longer linked to the world. Start the game again.')
            identity = uuid.uuid4().hex
            store.write(FOLDER / 'request.json', dict(id=identity, session=self.session, action=action, context=context, expires=int(time.time()) + 8, args=args))
            end = time.monotonic() + 10
            while time.monotonic() < end:
                if self.closed:
                    raise RuntimeError('This game session ended. Sign in again.')
                reply = store.read(FOLDER / 'response.json')
                if reply.get('id') == identity and reply.get('session') == self.session and all(key in reply for key in ('ok', 'context', 'message')):
                    return reply
                time.sleep(.05)
            raise RuntimeError(SILENT.get(action, 'The server did not confirm the request. Refresh the roster to check the result.'))

    def close(self):
        self.closed = True
        if store.read(FOLDER / 'session.json').get('session') == self.session:
            store.remove(FOLDER / 'session.json')
