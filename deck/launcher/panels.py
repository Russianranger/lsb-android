"""The companion panels over the running game: squadmates, inventory, guilds and shortcuts.

They show and ask the same things as the panels of LSB Android (Companion*.java). The world decides everything;
these pages only draw its answers and send one request at a time.
"""
import time

from .ui import Button, Dialog, Gap, Keyboard, Screen, Text

JOB_ROLES = ('auto', 'tank', 'damage', 'healer', 'support')


def capital(text):
    return text[:1].upper() + text[1:]


def span(seconds):
    """Rounded up, so a shown minute is never shorter than the real wait."""
    minutes = (int(seconds) + 59) // 60
    if minutes < 60:
        return f'{minutes} min'
    return f'{minutes // 60} h' + (f' {minutes % 60} min' if minutes % 60 else '')


def entries(source, key):
    found = (source or {}).get(key)
    return [entry for entry in found if isinstance(entry, dict)] if isinstance(found, list) else []


def words(source, key):
    found = (source or {}).get(key)
    return [str(entry) for entry in found if entry] if isinstance(found, list) else []


class Panel(Screen):
    """A page that is filled by calls and keeps what it shows until the next ones."""
    kicker, name, leaves = 'COMPANION', '', True

    def __init__(self):
        super().__init__()
        self.title, self.rows, self.tools, self.feedback, self.feedback_color = self.name, [], [], '', 'gold'
        self.waiting, self.due, self.behind, self.memory, self.page = False, None, None, {}, 0

    # What the pages use
    def reset(self, caption, back=None):
        self.memory[self.title] = (self.focus, self.scroll)
        self.title, self.rows, self.tools, self.behind, self.due = caption, [], [], back, None
        self.focus, self.scroll = self.memory.get(caption, (None, 0))
        self.page += 1
        self.message('')

    def message(self, text, color='gold'):
        self.feedback, self.feedback_color = text or '', color
        if self.app:
            self.app.dirty = True

    def note(self, text, color='text'):
        self.rows.append([Text(text, 'body' if color != 'muted' else 'small', color)])

    def tool(self, label, action):
        self.tools.append(self.button(label, action, small=True))

    def button(self, label, action, detail='', style='normal', enabled=True, small=False, weight=1, align=None):
        place = f'{self.title}|{len(self.rows)}|{len(self.tools) if small else label}'
        shown = self.page

        def press():
            if self.page == shown and not self.waiting:
                action()
        return Button(place, label, press, detail, style=style, enabled=enabled, weight=weight, align=align)

    def option(self, label, action, detail='', style='normal', enabled=True):
        self.rows.append([self.button(label, action, detail, style, enabled, align='left')])

    def line(self, *cells):
        self.rows.append(list(cells))

    def grid(self, cells, columns):
        for start in range(0, len(cells), columns):
            part = list(cells[start:start + columns])
            self.rows.append(part + [Gap(0) for _ in range(columns - len(part))])

    def confirm(self, label, question, action, style='primary'):
        self.app.push(Dialog(label, question, (label, action, style), ('Cancel', None)))

    def pick(self, caption, choices, chosen, back):
        self.reset(caption, back)
        longest = max(map(len, choices), default=0)
        self.grid([self.button(choice, lambda index=index: chosen(index)) for index, choice in enumerate(choices)], 2 if longest > 24 else 3 if longest > 14 else 5)

    def ask(self, title, value, limit, done, allowed=None):
        self.app.push(Keyboard(title, value, done, limit=limit, allowed=allowed))

    # The toolkit's side
    def build(self, ui):
        if self.tools:
            ui.row(*self.tools, *([Gap(0, weight=4 - len(self.tools))] if len(self.tools) < 4 else []))
        if self.feedback or self.waiting:
            ui.text(self.feedback or 'Waiting for the world…', 'body', self.feedback_color)
        for cells in self.rows:
            ui.row(*cells)

    def back(self):
        if self.behind:
            self.behind()
        else:
            self.app.close_panels()

    def handle(self, action):
        if action == 'back' and self.behind:
            self.behind()
            return True
        return False

    def poll(self):
        if self.due is not None and time.monotonic() >= self.due and not self.waiting:
            self.due = None
            self.refresh(background=True)
        return False

    def refresh(self, background=False):
        pass

    def opened(self):
        self.refresh()

    def supports(self, feature):
        return self.app.mailbox is not None and self.app.mailbox.features().get(feature, 0) > 0

    def extended(self):
        return self.app.mailbox is not None and self.app.mailbox.capability().get('companion') == 1

    def send(self, action, context, args, done, quiet=False):
        """done(reply, error) runs in the interface's thread, and only while this page is still the open one."""
        mailbox = self.app.mailbox
        if mailbox is None:
            return done(None, 'Start the game and enter the world first.')
        self.waiting = not quiet

        def finished(task):
            self.waiting = False
            if self not in self.app.stack:
                return
            error = None if task.error is None else str(task.error) or 'The world could not be reached.'
            if not isinstance(task.error, InterruptedError):
                done(task.result if task.error is None else None, error)
        self.app.start(lambda task: mailbox.request(action, context, args, lambda: self in self.app.stack), finished)


# --- Squadmates ------------------------------------------------------------------------------------------------------
class Squad(Panel):
    name = 'Squadmates'

    def __init__(self):
        super().__init__()
        self.roster, self.session, self.slot = None, '', 0

    def mate(self, slot):
        return next((mate for mate in entries(self.roster, 'slots') if mate.get('slot') == slot), None)

    def refresh(self, background=False):
        self.ask_world('list', {}, background)

    def unavailable(self, reason):
        self.roster, self.session, self.slot = None, '', 0
        self.reset('Squadmates')
        self.tool('Refresh', self.refresh)
        self.message(reason)
        self.due = time.monotonic() + 5

    def ask_world(self, action, args, background=False, then=None):
        if not background:
            self.message('Loading…' if then or action == 'list' else 'Waiting for the world…')
        page = self.page

        def answered(reply, error):
            if reply is None:
                return self.unavailable(error)
            token, info, roster = reply.get('context', ''), reply.get('message', ''), reply.get('roster')
            if not token or not isinstance(roster, dict) or not roster.get('revision') or not isinstance(roster.get('slots'), list):
                return self.unavailable(info or 'Enter the world to load your squadmates.')
            same = self.roster is not None and token == self.session and self.roster.get('revision') == roster['revision']
            changed = roster != self.roster
            known = self.roster is not None and token == self.session
            self.roster, self.session = roster, token
            if self.slot and (self.mate(self.slot) is None or not same and (background or not reply.get('ok'))):
                self.slot = 0
            if then is not None and known:
                if page == self.page:
                    return then(reply)
                return self.app.toast(info) if info else None   # B was pressed meanwhile
            if background and page != self.page:
                self.due = time.monotonic() + 5   # another page of this panel is open; it draws itself
            elif not background or changed:
                self.details(self.slot) if self.slot else self.show_roster()
                self.message(info)
            else:
                self.due = time.monotonic() + 5
        self.send(action, self.session, args, answered, quiet=background)

    def change(self, action, args, then=None):
        """On exactly the roster that is shown. The world checks the revision again."""
        self.ask_world(action, {**args, 'revision': self.roster['revision']}, then=then)

    def advanced(self):
        return bool(self.roster.get('extended')) and self.extended()

    @staticmethod
    def called(mate):
        return mate.get('state') in ('active', 'pending')

    @staticmethod
    def describe(mate):
        fallen = mate.get('fallen', 0)
        if fallen > 0:
            return f'Waiting for Raise {fallen // 60}:{fallen % 60:02d}'
        if mate.get('state') == 'away':
            venture = mate.get('venture')
            return 'Away' if not venture else 'Ready to claim' if not venture.get('seconds') else span(venture['seconds']) + ' left'
        return {'active': 'In party', 'pending': 'Rejoining', 'leaving': 'Leaving'}.get(mate.get('state'), 'Available')

    def show_roster(self):
        self.slot = 0
        mates = entries(self.roster, 'slots')
        self.reset(f"{(self.roster.get('character') or {}).get('name', '')}  ·  {len(mates)}/6")
        if len(mates) < 6:
            self.tool('Create', lambda: self.create('', self.roster['jobs'][0], 1))
        if self.supports('presets'):
            self.tool('Parties', lambda: Parties(self).show())
        if self.advanced() and any(self.called(mate) for mate in mates):
            self.tool('Dismiss all', lambda: self.confirm('Dismiss all', 'Dismiss all called squadmates? They stay on your roster.', lambda: self.change('dismiss_all', {})))
        self.tool('Refresh', self.refresh)
        calling = self.roster.get('calling')
        if calling:
            self.note(f"Calling {calling.get('name')}  ·  {calling.get('done')} of {calling.get('total')}", 'accent')
        for slot in range(1, 7):
            mate = self.mate(slot)
            if mate is None:
                continue
            self.line(self.button(f"{slot}  {mate['name']}", lambda slot=slot: self.details(slot), f"{mate.get('mainJob')} Lv. {mate.get('level')} · {self.describe(mate)}",
                                  'selected' if self.called(mate) else 'normal', weight=3, align='left'), self.party_action(mate) or Gap(0))
        empty = [str(slot) for slot in range(1, 7) if self.mate(slot) is None]
        if empty:
            self.note(('Empty slots: ' if len(empty) > 1 else 'Empty slot: ') + ', '.join(empty), 'muted')
        if not self.advanced():
            self.note('For jobs, equipment and ventures, update your world.', 'muted')
        self.due = time.monotonic() + 5

    def party_action(self, mate):
        slot, state = mate['slot'], mate.get('state')
        if mate.get('fallen', 0) > 0 and not self.called(mate):
            def raised(reply):
                self.details(self.slot) if self.slot else self.show_roster()
                self.message(reply.get('message'))
            return self.button('Raise', lambda: self.change('raise', dict(slot=slot), raised))
        if state == 'ready':
            return self.button('Summon', lambda: self.change('call', dict(slot=slot)))
        if self.called(mate):
            return self.button('Dismiss', lambda: self.change('dismiss', dict(slot=slot)))
        if state == 'away' and self.advanced() and (mate.get('venture') or {}).get('seconds', -1) == 0:
            return self.button('Claim', lambda: self.change('venture_claim', dict(slot=slot)))
        return None

    def details(self, slot):
        self.slot, mate = slot, self.mate(slot)
        name, main, sub, role, state = mate['name'], mate.get('mainJob', ''), mate.get('subJob', ''), mate.get('role', 'auto'), mate.get('state')
        self.reset(f"{name}  ·  {main}{'/' + sub if sub else ''} Lv. {mate.get('level')}", self.show_roster)
        self.tool('Roster', self.show_roster)
        self.tool('Refresh', self.refresh)
        needed = mate.get('needed', 0)
        self.note(f"{self.describe(mate)}   ·   {role}   ·   {mate.get('xp', 0)}{'/' + str(needed) if needed else ''} XP", 'gold')
        actions = [cell for cell in (self.party_action(mate),) if cell]
        if self.advanced() and state == 'ready':
            actions.append(self.button('Start venture', self.ventures))
        if actions:
            self.line(*actions)
        if self.supports('tactics'):
            tactics = Tactics(self, slot)
            self.line(self.button('Orders', tactics.orders), self.button('Behaviour', tactics.behaviour), self.button('Rules', tactics.rules),
                      *([self.button('Outfits', lambda: Outfits(self, slot).show('combat'))] if self.supports('outfits') else []))
        if not self.advanced():
            self.note('Update your world to manage this squadmate’s profile and ventures.', 'muted')
        else:
            venture = mate.get('venture')
            if venture:
                self.note(f"{venture.get('task')}  ·  {venture.get('rewards')}", 'accent')
            if state == 'ready':
                put = lambda action, key: lambda value: self.change(action, {'slot': slot, key: value})
                again = lambda: self.details(slot)
                self.line(self.button('Main job · ' + main, lambda: self.choose('Main job', self.jobs(), put('job', 'job'), again)),
                          self.button('Subjob · ' + (sub or 'none'), lambda: self.choose('Subjob', self.jobs(main), put('sub', 'job'), again)),
                          self.button('Role · ' + role, lambda: self.choose('Role', JOB_ROLES, put('role', 'role'), again)))
                self.line(self.button('Copy my gear', lambda: self.confirm('Copy my gear', f'Replace {name}’s {main} outfit with eligible base items from your worn gear?', lambda: self.change('equip', dict(slot=slot)))),
                          self.button('Use template gear', lambda: self.confirm('Use template gear', f'Clear {name}’s saved {main} outfit? Other jobs keep their gear.', lambda: self.change('unequip', dict(slot=slot)))))
            elif not venture:
                self.note('Dismiss this squadmate to change jobs, role or equipment.', 'muted')
            self.note('Trained jobs  ·  ' + str(mate.get('levels', '')))
            self.note('Equipment  ·  ' + str(mate.get('gear', '')))
            if state == 'ready':
                self.line(self.button(f'Release {name}…', lambda: self.confirm('Release ' + name, f'Permanently remove {name} from slot {slot}? All of this squadmate’s progress will be lost.',
                                                                              lambda: self.change('release', dict(slot=slot, name=name)), 'danger'), style='danger'))
        self.due = time.monotonic() + 5

    def jobs(self, without=None):
        return (['none'] if without else []) + [job for job in self.roster['jobs'] if job != without]

    def choose(self, caption, choices, chosen, back):
        self.pick(caption, list(choices), lambda index: chosen(choices[index]), back)

    def ventures(self):
        slot = self.slot
        self.reset('Start a venture', lambda: self.details(slot))
        for task in entries(self.roster, 'tasks'):
            name, wait, rewards = task.get('task', ''), span(task.get('seconds', 0)), task.get('rewards', '')
            self.option(f'{name}  ·  {wait}', lambda name=name, wait=wait, rewards=rewards: self.confirm('Send ' + self.mate(slot)['name'], f'{name}  ·  {wait} away\n{rewards}',
                                                                                                       lambda: self.change('venture_start', dict(slot=slot, task=name))), rewards)
        if not self.rows:
            self.note('No ventures are available.', 'muted')

    def create(self, name, job, level):
        self.reset('Create squadmate', self.show_roster)
        again = lambda **new: self.create(**{**dict(name=name, job=job, level=level), **new})
        self.option('Name', lambda: self.ask('Name, 3 to 15 letters', name, 15, lambda value: again(name=value[:1].upper() + value[1:].lower()), lambda c: c.isascii() and c.isalpha()), name or '3 to 15 letters')
        self.option('Job', lambda: self.choose('Main job', self.jobs(), lambda value: again(job=value), again), job)
        levels = [str(number) for number in range(1, self.roster.get('maxStartLevel', 1) + 1)]
        self.option('Starting level', lambda: self.choose('Starting level', levels, lambda value: again(level=int(value)), again), str(level))
        self.line(self.button('Create', lambda: self.change('new', dict(name=name, job=job, level=level)), style='primary', enabled=len(name) >= 3))


class Parties:
    """Up to five saved parties: who, in which order, with or without outfits and rules."""
    LIMIT = 5

    def __init__(self, squad):
        self.ui = squad

    def find(self, number):
        return next((preset for preset in entries(self.ui.roster, 'presets') if preset.get('preset') == number), None)

    def any_called(self):
        return any(self.ui.called(mate) for mate in entries(self.ui.roster, 'slots'))

    def show(self, message=''):
        ui = self.ui
        ui.reset('Parties', ui.show_roster)
        if self.any_called():
            ui.tool('Save party', self.choose_slot)
            ui.tool('Dismiss', lambda: ui.confirm('Dismiss party', 'Dismiss all called squadmates? They stay on your roster.', lambda: ui.change('dismiss_all', {}, lambda reply: self.show(reply.get('message')))))
        ui.tool('Roster', ui.show_roster)
        calling = ui.roster.get('calling')
        if calling:
            ui.note(f"Calling {calling.get('name')}  ·  {calling.get('done')} of {calling.get('total')}", 'accent')
        for number in range(1, self.LIMIT + 1):
            preset = self.find(number)
            if preset:
                members = ' · '.join(f"{mate.get('name')} {mate.get('job')}" for mate in entries(preset, 'members')) or 'No saved mates are left'
                ui.line(ui.button(f"{number}  {preset.get('name')}", lambda number=number: self.details(number), members, weight=3, align='left'), ui.button('Summon', lambda number=number: self.check(number)))
        if not entries(ui.roster, 'presets'):
            ui.note('Save the mates you have called now. You can keep five parties.' if self.any_called() else 'Call the mates you want together, then save them here as a party.', 'muted')
        ui.message(message)

    def check(self, number):
        """Ask the map what would happen. Only an exact, complete party is called without another question."""
        def answered(reply):
            data = reply.get('data')
            if not reply.get('ok') or not data:
                return self.show(reply.get('message'))
            if data.get('blocked'):
                return self.show(data['blocked'])
            missing, leaving, total = words(data, 'missing'), words(data, 'leaving'), len(data.get('members') or [])
            if not missing and not leaving:
                return self.summon(number, False)
            text = ('Not available now:\n' + '\n'.join(missing) + '\n' if missing else '') + ('Leaving first: ' + ', '.join(leaving) if leaving else '')
            self.ui.message('')
            if len(missing) < total:
                self.ui.confirm('Summon the others' if missing else 'Summon party', text, lambda: self.summon(number, bool(missing)))
            else:
                self.ui.app.alert(data.get('name', 'Party'), text)
        self.ui.ask_world('preset_check', dict(preset=number), then=answered)

    def summon(self, number, partial):
        self.ui.change('preset_call', dict(preset=number, partial=partial), lambda reply: self.show(reply.get('message')))

    def choose_slot(self):
        def chosen(index):
            preset = self.find(index + 1)
            if preset is None:
                self.ui.ask('Name of this party', f'Party {index + 1}', 20, lambda name: self.save(index + 1, name.strip()) if name.strip() else self.show())
            else:
                self.ui.confirm('Replace party', f"Replace {preset.get('name')} with the mates you have called now?", lambda: self.save(index + 1, preset.get('name')))
        self.ui.pick('Save party as', [f"{number}  ·  {(self.find(number) or {}).get('name', 'Empty')}" for number in range(1, self.LIMIT + 1)], chosen, self.show)

    def save(self, number, name):
        self.ui.change('preset_save', dict(preset=number, name=name, confirm=True), lambda reply: self.show(reply.get('message')))

    def details(self, number, message=''):
        ui, preset = self.ui, self.find(number)
        if preset is None:
            return self.show(message)
        name, members = preset.get('name', ''), entries(preset, 'members')
        ui.reset(name, self.show)
        ui.tool('Summon', lambda: self.check(number))
        ui.tool('Rename', lambda: ui.ask('Name of this party', name, 20, lambda value: value.strip() and ui.change('preset_rename', dict(preset=number, name=value.strip()), lambda reply: self.details(number, reply.get('message')))))
        if self.any_called():
            ui.tool('Replace…', lambda: ui.confirm('Replace party', f'Replace {name} with the mates you have called now?', lambda: self.save(number, name)))
        ui.tool('Delete…', lambda: ui.confirm('Delete party', f'Delete {name}? Your squadmates stay on the roster.', lambda: ui.change('preset_delete', dict(preset=number), lambda reply: self.show(reply.get('message'))), 'danger'))
        for index, mate in enumerate(members, 1):
            change = lambda edit, index=index: ui.change('preset_order', dict(preset=number, index=index, edit=edit), lambda reply: self.details(number, '' if reply.get('ok') else reply.get('message')))
            sub = mate.get('sub')
            ui.line(Text(f"{index}  {mate.get('name')}\n{mate.get('job')}{'/' + sub if sub else ''} · {mate.get('role')}", 'small', weight=2),
                    ui.button('Up', lambda change=change: change('up'), enabled=index > 1), ui.button('Down', lambda change=change: change('down'), enabled=index < len(members)),
                    ui.button('Outfits ' + ('on' if mate.get('gear', True) else 'off'), lambda change=change: change('gear'), style='selected' if mate.get('gear', True) else 'normal', weight=1.6),
                    ui.button('Rules ' + ('on' if mate.get('rules', True) else 'off'), lambda change=change: change('rules'), style='selected' if mate.get('rules', True) else 'normal', weight=1.5),
                    ui.button('Remove', lambda change=change: change('remove'), enabled=len(members) > 1, weight=1.3))
        ui.note('The order decides who joins first and which job an artifact quest looks at after your own.', 'muted')
        ui.message(message)


class Outfits:
    """Outfits copy base items the character owns. The originals never leave their owner."""
    def __init__(self, squad, slot):
        self.ui, self.slot = squad, slot

    def show(self, outfit):
        self.ui.ask_world('outfit', dict(slot=self.slot, set=outfit), then=lambda reply: self.draw(reply, outfit))

    def draw(self, reply, outfit):
        ui, data = self.ui, reply.get('data')
        if not data or 'pieces' not in data:
            ui.details(self.slot)
            return ui.message(reply.get('message'))
        ui.reset(f"{data.get('name')}  ·  {data.get('job')} {data.get('level')}", lambda: ui.details(self.slot))
        ui.line(*(ui.button(entry.get('title', ''), lambda entry=entry: self.show(entry['id']), f"{entry.get('count', 0)} items", 'selected' if entry.get('id') == outfit else 'normal', align='center') for entry in entries(data, 'sets')))
        combat, pieces = outfit == 'combat', entries(data, 'pieces')
        ui.note(('Worn in every fight, and whenever no other outfit applies.' if combat else 'Replaces only the pieces set here.') + f" Ranked for {data.get('style')}.", 'muted')
        ui.line(ui.button('Use suggestions', lambda: ui.confirm('Use suggestions', 'Fill this outfit with the suggested items you own? Every other outfit stays as it is.', lambda: self.edit(outfit, 'best')), enabled=any(piece.get('best', 0) > 0 for piece in pieces)),
                ui.button('Copy my gear', lambda: ui.confirm('Copy my gear', 'Replace this outfit with the eligible items you are wearing?', lambda: self.edit(outfit, 'worn'))),
                ui.button('Clear', lambda: ui.confirm('Clear outfit', 'Remove every item from this outfit?', lambda: self.edit(outfit, 'clear'), 'danger')))
        for piece in pieces:
            name = capital(piece.get('name', '')) if piece.get('item', 0) > 0 else 'Template' if combat else 'Same as combat'
            hint = piece.get('problem') or (f"Suggested: {capital(piece.get('bestName', ''))}  ·  {', '.join(words(piece, 'reasons'))}" if piece.get('best', 0) > 0 else '')
            ui.option(f"{piece.get('title')}  ·  {name}", lambda piece=piece: self.candidates(outfit, piece['equip']), hint, 'danger' if piece.get('problem') else 'normal')
        ui.message(reply.get('message'))

    def candidates(self, outfit, equip):
        ui = self.ui

        def answered(reply):
            data = reply.get('data')
            if not data or not reply.get('ok'):
                return self.show(outfit)
            ui.reset(f"{data.get('piece')}  ·  {data.get('title')}", lambda: self.show(outfit))
            worn = data.get('item', 0)
            if worn > 0:
                ui.option('Remove this item' if outfit == 'combat' else 'Use the combat piece', lambda: self.edit(outfit, 'piece', equip, 0))
            for item in entries(data, 'candidates'):
                problem = item.get('problem')
                ui.option(('✓  ' if item['item'] == worn else '') + f"{capital(item.get('name', ''))}  ·  Lv. {item.get('level')}  ·  score {item.get('score')}", lambda item=item: self.edit(outfit, 'piece', equip, item['item']),
                          problem or ', '.join(words(item, 'reasons')) or 'No bonus for this style', 'selected' if item['item'] == worn else 'normal', not problem)
            if not entries(data, 'candidates'):
                ui.note(f"You own nothing this job can wear here at level {data.get('level')}.", 'muted')
        ui.ask_world('outfit', dict(slot=self.slot, set=outfit, equip=equip), then=answered)

    def edit(self, outfit, edit, equip=0, item=0):
        args = dict(slot=self.slot, set=outfit, edit=edit)
        if edit == 'piece':
            args.update(equip=equip, item=item)

        def answered(reply):
            if reply.get('data'):
                self.draw(reply, outfit)
            else:
                self.ui.app.alert('Outfit not changed', reply.get('message') or 'The world did not take this change.')
                self.show(outfit)
        self.ui.change('outfit_edit', args, answered)


class Tactics:
    """Behaviour, one-shot orders, and rules for each job."""
    WAITS = dict(mp='needs MP', tp='needs TP', silenced='silenced', amnesia='amnesia', helpless='cannot act', unknown='not at this level')
    OUTFITS = {'': 'as usual', 'cast': 'Casting', 'ws': 'Weapon skills', 'idle': 'Idle'}
    FIELDS = ('enabled', 'target', 'cond1', 'arg1', 'cond2', 'arg2', 'action', 'choice', 'cooldown', 'gear')

    def __init__(self, squad, slot):
        self.ui, self.slot, self.words = squad, slot, None

    def open(self, page, draw):
        def answered(reply):
            data = reply.get('data')
            if not data or not reply.get('ok'):
                self.ui.details(self.slot)
                self.ui.message(reply.get('message'))
            else:
                draw(data)
        self.ui.ask_world('tactics', dict(slot=self.slot, page=page), then=answered)

    def heading(self, data, caption):
        self.ui.reset(f"{data.get('name')}  ·  {caption}", lambda: self.ui.details(self.slot))

    @staticmethod
    def title(choices, value):
        return next((entry.get('title', '?') for entry in choices if entry.get('id') == value), '?')

    def behaviour(self):
        self.open('behaviour', self.draw_behaviour)

    def draw_behaviour(self, data, message=''):
        ui = self.ui
        self.heading(data, 'Behaviour')
        for setting in entries(data, 'settings'):
            choices = entries(setting, 'choices')

            def chosen(index, setting=setting, choices=choices):
                value = choices[index]['id']

                def answered(reply):
                    if reply.get('ok'):
                        setting['value'] = value
                    self.draw_behaviour(data, reply.get('message'))
                ui.change('behave', dict(slot=self.slot, setting=setting['id'], value=value), answered)
            ui.option(f"{setting.get('title')}  ·  {self.title(choices, setting.get('value', 0))}", lambda setting=setting, choices=choices, chosen=chosen: ui.pick(
                setting.get('title', ''), [capital(choice.get('title', '')) for choice in choices], chosen, lambda: self.draw_behaviour(data)), style='selected' if setting.get('value') else 'normal')
        ui.note('A mate without any change here keeps the behaviour of its role.', 'muted')
        ui.message(message)

    def orders(self):
        self.open('orders', self.draw_orders)

    def draw_orders(self, data, message=''):
        ui = self.ui
        self.heading(data, 'Orders')
        ui.tool('Refresh', self.orders)
        ui.note(f"TP {data.get('tp', 0)}   ·   MP {data.get('mp', 0)}" + ('   ·   Resting' if data.get('resting') else ''), 'gold')
        if data.get('result'):
            ui.note('Last order: ' + data['result'], 'accent')
        spells = entries(data, 'spells')
        groups = [('Weapon skills', 'ws', entries(data, 'skills')), ('Job abilities', 'ability', entries(data, 'abilities'))]
        groups += [(caption, 'spell', [spell for spell in spells if spell.get('group') == group]) for group, caption in
                   (('heal', 'Cure'), ('raise', 'Raise'), ('remove', 'Remove ailments'), ('support', 'Support'), ('weaken', 'Weaken'), ('nuke', 'Damage'))]
        for caption, kind, found in groups:
            if not found:
                continue
            ui.note(caption, 'muted')
            cells = []
            for entry in found:
                give = lambda kind=kind, entry=entry: ui.change('order', dict(slot=self.slot, kind=kind, id=entry['id']), lambda reply: self.open('orders', lambda fresh: self.draw_orders(fresh, reply.get('message'))))
                wait = entry.get('wait')
                detail = '  ·  '.join(filter(None, (f"{entry['mp']} MP" if entry.get('mp') else '', self.WAITS.get(wait, wait) if wait else '')))
                cells.append(ui.button(capital(entry.get('title', '')), give, detail or 'Ready', align='left'))
            ui.grid(cells, 4)
        ui.message(message)

    def rules(self):
        self.open('rules', self.draw_rules)

    def draw_rules(self, data, message=''):
        if self.words is None:   # the editor's lists stay the same while this page is open
            def known(words_):
                self.words = words_
                self.draw_rules(data, message)
            return self.open('vocabulary', known)
        ui, rules, limit = self.ui, entries(data, 'rules'), data.get('limit', 16)
        self.heading(data, 'Rules for ' + str(data.get('job', '')))
        if data.get('note'):
            ui.note(data['note'], 'alert')
        for number, rule in enumerate(rules, 1):
            on = rule.get('enabled', True)
            ui.option(f'{number}  {self.describe(rule)}' + ('' if on else '  (off)'), lambda number=number: self.rule_menu(data, number), rule.get('problem', ''), 'danger' if rule.get('problem') else 'normal')
        if not rules:
            ui.note('No rules for this job. The role decides on its own. Start from a ready-made profile or add one rule.', 'muted')

        def profile():
            starters = entries(data, 'starters')

            def chosen(index):
                use = lambda: self.change(dict(slot=self.slot, edit='starter', name=starters[index]['id']))
                self.draw_rules(data)
                if rules:
                    ui.confirm('Replace rules', f"Replace all {len(rules)} rules for this job with the {starters[index].get('title')} profile?", use)
                else:
                    use()
            ui.pick('Ready-made profile', [capital(starter.get('title', '')) for starter in starters], chosen, lambda: self.draw_rules(data))
        blank = dict(enabled=True, target='party', cond1='hp_below', arg1=0, cond2='', arg2=0, action='cure', choice=0, cooldown=0, gear='')
        ui.line(ui.button('Add rule', lambda: self.edit(data, 0, dict(blank)), enabled=len(rules) < limit), ui.button('Ready-made profile', profile),
                ui.button('Clear', lambda: ui.confirm('Clear rules', 'Remove every rule for this job? Behaviour and outfits stay.', lambda: self.change(dict(slot=self.slot, edit='clear')), 'danger'), enabled=bool(rules)))
        if data.get('used'):
            ui.note('Last used  ·  ' + data['used'], 'accent')
        if data.get('rejected'):
            ui.note('Last held back  ·  ' + data['rejected'], 'muted')
        ui.note('The first rule that fits and can be used wins. When none can, the role carries on.', 'muted')
        ui.message(message)

    def change(self, args):
        def answered(reply):
            data = reply.get('data')
            if data and reply.get('ok'):
                self.draw_rules(data, reply.get('message'))
            else:
                self.open('rules', lambda fresh: self.draw_rules(fresh, reply.get('message')))
        self.ui.change('rule_edit', args, answered)

    def rule_menu(self, data, number):
        ui, rules = self.ui, entries(data, 'rules')
        rule = rules[number - 1]
        step = lambda edit: lambda: self.change(dict(slot=self.slot, index=number, edit=edit))
        ui.reset(f'Rule {number}', lambda: self.draw_rules(data))
        ui.note(self.describe(rule))
        if rule.get('problem'):
            ui.note(rule['problem'], 'alert')
        ui.line(ui.button('Edit', lambda: self.edit(data, number, dict(rule))), ui.button('Turn off' if rule.get('enabled', True) else 'Turn on', step('toggle')),
                ui.button('Duplicate', step('copy'), enabled=len(rules) < data.get('limit', 16)))
        ui.line(ui.button('Move up', step('up'), enabled=number > 1), ui.button('Move down', step('down'), enabled=number < len(rules)),
                ui.button('Delete', lambda: ui.confirm('Delete rule', 'Delete this rule?\n' + self.describe(rule), step('delete'), 'danger'), style='danger'))

    @staticmethod
    def side(target):
        return target if target in ('enemy', 'fallen') else 'ally'

    def find(self, name, value):
        choices = entries(self.words, name)
        return next((entry for entry in choices if entry.get('id') == value), choices[0] if choices else {})

    def condition(self, rule, which):
        entry, value = self.find('conditions', rule.get('cond' + which)), rule.get('arg' + which, 0)
        extra = {'percent': f' {value}%', 'tp': f' {value}', 'status': ' ' + self.title(entries(self.words, 'statuses'), value), 'element': ' ' + self.title(entries(self.words, 'elements'), value)}
        return entry.get('title', '') + extra.get(entry.get('kind'), '')

    def choice(self, rule):
        kind = self.find('deeds', rule.get('action')).get('kind')
        if not kind:
            return ''
        if not rule.get('choice'):
            return 'any known'
        name = self.title(entries(self.words, kind), rule['choice'])
        return 'a saved choice' if name == '?' else capital(name)

    def describe(self, rule):
        chosen = self.choice(rule)
        return (f"{self.title(entries(self.words, 'targets'), rule.get('target'))}  ·  {self.condition(rule, '1')}" + (' and ' + self.condition(rule, '2') if rule.get('cond2') else '')
                + '  →  ' + self.title(entries(self.words, 'deeds'), rule.get('action')) + (f' ({chosen})' if chosen else ''))

    def edit(self, data, number, rule, message=''):
        ui = self.ui
        again = lambda: self.edit(data, number, rule)
        ui.reset('New rule' if number == 0 else f'Rule {number}', lambda: self.draw_rules(data))

        def save():
            args = dict(slot=self.slot, edit='save' if number else 'add', rule={key: rule.get(key) for key in self.FIELDS})
            if number:
                args['index'] = number

            def answered(reply):
                if reply.get('ok') and reply.get('data'):
                    self.draw_rules(reply['data'], reply.get('message'))
                else:
                    self.edit(data, number, rule, reply.get('message'))
            ui.change('rule_edit', args, answered)

        def who():
            targets = entries(self.words, 'targets')
            ui.pick('Who', [capital(target.get('title', '')) for target in targets], lambda index: (self.retarget(rule, targets[index]['id']), again()), again)

        def cooldown():
            seconds = (0, 3, 5, 10, 15, 20, 30, 45, 60, 120, 180, 300, 600)
            ui.pick('At most once in', ['Every time' if not value else f'{value} s' if value < 60 else f'{value // 60} min' for value in seconds], lambda index: (rule.update(cooldown=seconds[index]), again()), again)

        def outfit():
            names = list(self.OUTFITS)
            ui.pick('Outfit for this action', list(self.OUTFITS.values()), lambda index: (rule.update(gear=names[index]), again()), again)
        chosen = self.choice(rule)
        ui.option('Who', who, self.title(entries(self.words, 'targets'), rule.get('target')))
        ui.option('When', lambda: self.pick_condition(rule, '1', again), self.condition(rule, '1'))
        ui.option('And', lambda: self.pick_condition(rule, '2', again), self.condition(rule, '2') if rule.get('cond2') else 'No second condition')
        ui.option('Do', lambda: self.pick_deed(rule, again), self.title(entries(self.words, 'deeds'), rule.get('action')) + (f'  ·  {chosen}' if chosen else ''))
        wait = rule.get('cooldown', 0)
        ui.line(ui.button('At most every', cooldown, 'time it fits' if not wait else f'{wait} s', align='left'), ui.button('Outfit', outfit, self.OUTFITS.get(rule.get('gear', ''), ''), align='left'))
        ui.line(ui.button('Save this rule', save, style='primary'))
        if not entries(self.words, 'skills'):
            ui.note('Call this mate to choose one weapon skill. Until then, “any known” is used.', 'muted')
        ui.message(message)

    def retarget(self, rule, target):
        """A new target keeps every part that still makes sense for it."""
        rule['target'] = target
        for which in ('1', '2'):
            side = self.find('conditions', rule.get('cond' + which)).get('side')
            if rule.get('cond' + which) and side and side != self.side(target):
                rule['cond' + which], rule['arg' + which] = 'always' if which == '1' else '', 0
        deeds = self.deeds(target)
        if deeds and all(deed.get('id') != rule.get('action') for deed in deeds):
            rule['action'], rule['choice'] = deeds[0]['id'], 0

    def deeds(self, target):
        def fits(side):
            if side == 'self':
                return target == 'self'
            return side == 'fallen' if self.side(target) == 'fallen' else not side or side == self.side(target)
        return [deed for deed in entries(self.words, 'deeds') if fits(deed.get('side') or '')]

    def pick_condition(self, rule, which, again):
        fitting = [dict(id='', title='No second condition')] if which == '2' else []
        fitting += [entry for entry in entries(self.words, 'conditions') if not (which == '2' and entry.get('id') == 'always') and (entry.get('side') or self.side(rule['target'])) == self.side(rule['target'])]

        def chosen(index):
            entry = fitting[index]

            def finish(value):
                rule['cond' + which], rule['arg' + which] = entry['id'], value
                again()
            kind = entry.get('kind')
            if kind in ('percent', 'tp'):
                values = self.words.get('percents' if kind == 'percent' else 'tps') or []
                self.ui.pick(entry['title'], [f"{value}{'%' if kind == 'percent' else ''}" for value in values], lambda at: finish(values[at]), again)
            elif kind in ('status', 'element'):
                values = entries(self.words, 'statuses' if kind == 'status' else 'elements')
                self.ui.pick(entry['title'], [capital(value.get('title', '')) for value in values], lambda at: finish(values[at]['id']), again)
            else:
                finish(0)
        self.ui.pick('When' if which == '1' else 'And', [capital(entry.get('title', '')) for entry in fitting], chosen, again)

    def pick_deed(self, rule, again):
        deeds = self.deeds(rule['target'])

        def chosen(index):
            deed = deeds[index]

            def finish(value):
                rule['action'], rule['choice'] = deed['id'], value
                again()
            if not deed.get('kind'):
                return finish(0)
            choices = ([dict(id=0, title='Any known')] if deed['kind'] == 'skills' else []) + entries(self.words, deed['kind'])
            if not choices:
                again()
                return self.ui.message('This mate knows nothing of that kind at its level.')
            self.ui.pick(deed.get('title', ''), [capital(choice.get('title', '')) for choice in choices], lambda at: finish(choices[at]['id']), again)
        self.ui.pick('Do', [capital(deed.get('title', '')) for deed in deeds], chosen, again)


# --- Inventory -------------------------------------------------------------------------------------------------------
class Inventory(Panel):
    """Every open container, a search over all of them, and moving items between them."""
    name = 'Inventory'
    FILTERS = ('All', 'Gear', 'Stacks', 'Equipped')

    def __init__(self):
        super().__init__()
        self.storage, self.box, self.session, self.search, self.shown, self.filter = None, None, '', '', 0, 0

    def unavailable(self, reason):
        self.storage = self.box = None
        self.reset('Inventory')
        self.tool('Refresh', self.refresh)
        self.message(reason)
        self.due = time.monotonic() + 5

    def refresh(self, background=False, note=''):
        if not self.supports('storage'):
            return self.unavailable('Enter your world to see your items.')
        self.message('Reading your items…')

        def answered(reply, error):
            storage = (reply or {}).get('storage')
            if reply is None or not reply.get('ok') or not storage:
                return self.unavailable(error or reply.get('message') or 'Enter the world to see your items.')
            if self.storage is not None and storage.get('character') != self.storage.get('character') and (self.shown or self.search):
                self.storage, self.shown, self.search = None, 0, ''   # another character starts with its own bag
                return self.refresh()
            self.session, self.storage, self.box = reply.get('context', ''), storage, storage.get('container') or {}
            self.draw_items(note)
        self.send('storage', '', dict(name=self.search) if self.search else {'from': self.shown}, answered)

    def place(self, number):
        return next((place for place in entries(self.storage, 'containers') if place.get('id') == number), {})

    def draw_items(self, note=''):
        storage = self.storage
        self.reset(f"{storage.get('character')}  ·  {storage.get('gil', 0):,} gil")
        here = self.place(self.shown)
        self.tool('Everywhere' if self.search else f"{here.get('name')}  {here.get('used')}/{here.get('capacity')}", self.choose_place)
        self.tool(f'“{self.search}”' if self.search else 'Search', lambda: self.ask('Part of a name', self.search, 24, self.start_search))
        self.tool('Refresh', self.refresh)
        if self.search:
            self.tool('End search', lambda: self.start_search(''))
        else:
            def use(index):
                self.filter = index
                self.draw_items()
            self.line(*(self.button(name, lambda index=index: use(index), style='selected' if index == self.filter else 'normal') for index, name in enumerate(self.FILTERS)))
            if not self.box.get('open', True):
                self.note(str(self.box.get('reason', 'Closed')) + '.', 'muted')
        items = entries(storage, 'results') if self.search else entries(self.box, 'items')
        cells = []
        for item in items:
            quantity = item.get('quantity', 1)
            if not self.search and (self.filter == 1 and not item.get('gear') or self.filter == 2 and quantity == 1 or self.filter == 3 and not item.get('equipped')):
                continue
            detail = ', '.join(filter(None, (item.get('place') if self.search else '', item.get('held'), item.get('note'))))
            cells.append(self.button(capital(item.get('name', '')) + (f'  ×{quantity}' if quantity > 1 else ''), lambda item=item: self.open_item(item), detail, align='left', style='selected' if item.get('held') else 'normal'))
        self.grid(cells, 3)
        if not cells:
            self.note('Nothing with that name in an open container.' if self.search else 'This container is empty.' if not items else 'No item here fits this filter.', 'muted')
        self.message(note)

    def start_search(self, value):
        self.search = value.strip()
        self.refresh()

    def choose_place(self):
        def use(place):
            self.shown, self.search, self.filter = place['id'], '', 0
            self.refresh()
        self.reset('Containers', self.draw_items)
        self.grid([self.button(place.get('name', ''), lambda place=place: use(place), f"{place.get('used')} / {place.get('capacity')}" if place.get('open') else place.get('reason', 'Closed'), enabled=bool(place.get('open')), align='left')
                   for place in entries(self.storage, 'containers')], 3)

    def open_item(self, item):
        origin, quantity = item.get('container', self.shown), item.get('quantity', 1)
        self.reset(capital(item.get('name', '')) + (f'  ×{quantity}' if quantity > 1 else ''), self.draw_items)
        self.note(f"{self.place(origin).get('name')}, slot {item.get('slot')}" + (f"   ·   {item['note']}" if item.get('note') else ''), 'muted')
        if item.get('held'):
            return self.note(f"{item['held']}. Free it in the game before moving it.")
        self.note('Move to', 'gold')
        cells, closed = [], []
        for place in entries(self.storage, 'containers'):
            if place.get('id') == origin or place.get('gearOnly') and not item.get('gear'):
                continue
            if not place.get('open'):
                closed.append(place.get('name', ''))
                continue
            free = place.get('capacity', 0) - place.get('used', 0)
            cells.append(self.button(place.get('name', ''), lambda place=place: self.amount(item, origin, place, quantity), f'{free} free' if free > 0 else 'full', align='left'))
        self.grid(cells, 4)
        if not cells:
            self.note('No other container is open here.')
        if closed:
            self.note('Closed here: ' + ', '.join(closed), 'muted')

    def amount(self, item, origin, place, amount):
        quantity = item.get('quantity', 1)
        if quantity == 1:
            return self.move(item, origin, place['id'], 1)
        self.reset(f"{capital(item.get('name', ''))}  →  {place.get('name')}", lambda: self.open_item(item))
        self.line(Text(f'{amount} of {quantity}', 'big', 'gold', 'center'))
        steps = []
        for step in (-10, -1, 1, 10):
            following = max(1, min(quantity, amount + step))
            steps.append(self.button(f'+{step}' if step > 0 else f'−{-step}', lambda following=following: self.amount(item, origin, place, following), enabled=following != amount))
        self.line(*steps)
        self.line(self.button('One', lambda: self.amount(item, origin, place, 1)), self.button('Half', lambda: self.amount(item, origin, place, max(1, quantity // 2))), self.button('Full stack', lambda: self.amount(item, origin, place, quantity)))
        self.line(self.button(f'Move {amount}', lambda: self.move(item, origin, place['id'], amount), style='primary'))

    def move(self, item, origin, target, amount):
        self.message('Moving in the game…')

        def answered(reply, error):
            # Without an answer the move may still have happened, so the real containers are read again.
            if reply is None or not isinstance(reply.get('changed'), list) or self.search:
                return self.refresh(note=error or (reply or {}).get('message', ''))
            for fresh in entries(reply, 'changed'):
                places = self.storage['containers']
                for index, place in enumerate(places):
                    if place.get('id') == fresh.get('id'):
                        places[index] = fresh
                if fresh.get('id') == self.shown:
                    self.box = fresh
            self.draw_items()
            self.message(reply.get('message'), 'gold' if reply.get('ok') else 'alert')
        self.send('storage_move', self.session, {'from': origin, 'slot': item['slot'], 'item': item['id'], 'stamp': item['stamp'], 'quantity': amount, 'to': target}, answered)


# --- Guilds ----------------------------------------------------------------------------------------------------------
class Guilds(Panel):
    name = 'Guilds'

    def __init__(self):
        super().__init__()
        self.data = None

    def unavailable(self, reason):
        self.data = None
        self.reset('Guilds')
        self.tool('Refresh', self.refresh)
        self.message(reason)
        self.due = time.monotonic() + 5

    def refresh(self, background=False):
        if not self.supports('guilds'):
            return self.unavailable('Enter your world to see your guild contracts.')
        self.message('Reading the guilds…')

        def answered(reply, error):
            data = (reply or {}).get('data')
            if reply is None or not reply.get('ok') or not data:
                return self.unavailable(error or reply.get('message') or 'Enter the world to see your guilds.')
            self.data = data
            self.draw_guilds()
        self.send('guilds', '', {}, answered)

    def draw_guilds(self):
        data = self.data
        self.reset(data.get('character', 'Guilds'))
        self.tool('Refresh', self.refresh)
        self.note(f"Guild Points reset in {span(data.get('pointsReset', 0))}   ·   New shop stock in {span(data.get('delivery', 0))}   ·   {data.get('day')} {data.get('hour')}:{data.get('minute', 0):02d}", 'accent')
        ventures = entries(data, 'ventures')
        if ventures:
            self.note('Ventures  ·  ' + '   '.join(f"{venture.get('name')} " + ('is back' if not venture.get('seconds') else 'in ' + span(venture['seconds'])) for venture in ventures), 'gold')
        cells = []
        for guild in entries(data, 'guilds'):
            none = guild.get('contract') == 'none'
            state = ('No contract' if none else 'New contract, trades start tomorrow' if guild.get('waiting') else 'Done for today' if not guild.get('remaining')
                     else f"{capital(guild.get('itemName', ''))}  ×{guild.get('held', 0)}  ·  {guild['remaining']:,} left")
            cells.append(self.button(f"{guild.get('name')}  ·  {guild.get('rankName')} {guild.get('skill')}", lambda guild=guild: self.show_guild(guild), state, 'normal' if none else 'selected', align='left'))
        self.grid(cells, 2)

    def show_guild(self, guild):
        self.reset(f"{guild.get('name')}  ·  {guild.get('rankName')} {guild.get('skill')}", self.draw_guilds)
        contract = guild.get('contract')
        if contract == 'none':
            self.note('You can sign a contract with this guild’s representative.' if guild.get('canSign') else 'Contracts open at Novice. Take the rank tests of this guild first.')
        else:
            self.note(('First contract' if contract == 'primary' else 'Additional contract') + f"   ·   {guild.get('points', 0):,} points", 'gold')
            if guild.get('waiting'):
                self.note('You changed guilds today. Trades start after the next reset.')
            else:
                self.note(f"Today’s item: {capital(guild.get('itemName', ''))}, you hold {guild.get('held', 0)} in all storage")
                self.note(f"Still accepted today: {guild.get('remaining', 0):,} points")
        shop = guild.get('shop')
        if shop:
            self.note(f"Shop: {shop.get('name')}, {shop.get('place')}, {shop.get('opens')}:00–{shop.get('closes')}:00" + (', closes in ' if shop.get('open') else ', opens in ') + span(shop.get('changes', 0))
                      + (f", closed on {shop['holiday']}" if shop.get('holiday') else ''), 'muted')


# --- Shortcuts -------------------------------------------------------------------------------------------------------
class Actions(Panel):
    """Fixed FFXI shortcuts. The panel closes and the game gets the key."""
    name = 'Actions'
    CONTROL = (('Attack', 'a'), ('Check', 'c'), ('Rest', 'h'), ('Items', 'i'), ('Magic', 'm'), ('Abilities', 'j'), ('Weapon skills', 'w'), ('Pet', 'b'), ('Equipment', 'e'))
    TARGETS = (('Self', 'F1'), ('Party 2', 'F2'), ('Party 3', 'F3'), ('Party 4', 'F4'), ('Party 5', 'F5'), ('Party 6', 'F6'), ('Nearest NPC', 'F8'), ('Nearest player', 'F9'))

    def opened(self):
        self.reset('Actions')
        press = self.app.press_in_game
        self.note('The game gets the key when this closes. Finish typing in the chat first.', 'muted')
        cells = [self.button(label, lambda key=key: press('control', key)) for label, key in self.CONTROL]
        cells += [self.button(label, lambda word=word: press('text', word)) for label, word in (('Map', '/map'), ('Fish', '/fish'), ('Sit', '/sit'))]
        self.grid(cells, 4)
        self.note('Target', 'gold')
        self.grid([self.button(label, lambda key=key: press('key', key)) for label, key in self.TARGETS], 4)
