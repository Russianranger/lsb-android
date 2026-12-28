"""What the visibility tests have to show: windows/visibility.h against a model of the client's
check, whose graphics chip runs two frames behind. Counted in frames, so that the numbers are
the same everywhere: on Windows (tests/windows/run.py), and with Wine and FEX on ARM."""
import re

CASES = ('answers', 'exact', 'strangers', 'end')


def rows(text):
    """One line of the test program for each part of a case."""
    return {row['case']: row for row in (dict((k, v if k == 'case' else float(v)) for k, v in re.findall(r'(\w+)=([\w.-]+)', line))
                                         for line in re.findall(r'^LSB_SIGHT (case=.*)$', text, re.M))}


def judge(case, text, sight, check):
    """sight: the same thing as runtime/frame_rate.py tells it."""
    seen = rows(text)
    check(seen and all(row['wrong'] == row['misuse'] == 0 for row in seen.values()) and ' told ' not in text,
          'every character is told what its own earlier picture shows: '+case)
    if case == 'answers':
        check(set(seen) == {'ebp', 'esi', 'ebx', 'edi', 'each-frame', 'each-second', 'much-later', 'crowd'} and seen['much-later']['checked'] == 6012 and seen['much-later']['again'] > 200,
              'whichever register holds the character, and however often it is checked')
        check(not any(row['waits'] for row in seen.values()) and sight['own_way'] == sight['lost'] == 0 and sight['from_earlier'] > 5900,
              'without a single wait for the graphics chip: %d answers, %s microseconds each' % (sight['from_earlier'], sight['read_us']))
    elif case == 'exact':
        check(seen['off']['waits'] == seen['off']['checked'] == 800 and seen['on']['waits'] == 0 and seen['off-again']['waits'] == 20,
              'switched off, the client waits as before, and it can be switched during play')
        check(sight['own_way'] == 820 and 1 < sight['own_way_ms'] < 60, 'the time of these waits is measured: %s ms each' % sight['own_way_ms'])
    elif case == 'strangers':
        check(seen['twice']['waits'] == 10 and seen['shared']['waits'] >= 239 and seen['strangers']['waits'] == 29 and sight['unknown_character'] == 9,
              'a second check in one frame, an object for everybody, other readings and other threads get their own picture')
    elif case == 'end':
        check(len(seen) == 3 and all(row['alive'] == 35 and row['left'] == row['after'] == row['waits'] == 0 for row in seen.values()),
              'the pictures kept here let go of the device when the client does')


def judge_real_pictures(waiting, answering, check):
    """The same model with a real Direct3D 8: text and report without the change, and with it."""
    (text, sight), (quick_text, quick) = waiting, answering
    before, after = rows(text)['wait'], rows(quick_text)['answer']
    check(before['wrong'] == after['wrong'] == 0 and before['checked'] == after['checked'] == 2880 and 'device left=0' in text and 'device left=0' in quick_text,
          'the pictures of 2880 checks are right in both ways, and the device ends as it should')
    check(sight['own_way'] == 2880 and not sight['active'] and quick['own_way'] == quick['lost'] == quick['unknown_character'] == 0 and quick['from_earlier'] == 2848 and quick['characters'] == 32,
          'all of them are recognised, and none needs the old way')
    # A few of them can wait on a busy machine: the chip is simulated by the same cores.
    check(quick['waited_anyway'] <= 60 and quick['read_us'] < 100 and sight['own_way_ms']*1000 > 3*quick['read_us'] and after['scene_ms'] < before['scene_ms'],
          'a reading takes %s microseconds instead of %s ms, and the scene %s instead of %s ms' % (quick['read_us'], sight['own_way_ms'], after['scene_ms'], before['scene_ms']))


def judge_comparison(text, compared, frames, check):
    """A recording leaves out one speed-up at a time, and shows what each one saves. The
    recorder wraps the same calls, and keeps those seconds out of its own numbers."""
    parts = [(int(a), float(b)) for a, b in re.findall(r'^LSB_SIGHT part=(\d) at=([\d.]+)', text, re.M)]
    check([p for p, _ in parts] == [0, 1, 0, 2, 0, 1, 0, 2, 0] and all(abs(at-due) < 1.5 for (_, at), due in zip(parts[1:], (9, 15, 24, 30, 39, 45, 54, 60))),
          'each speed-up is left out for six seconds twice a minute, one at a time: %s' % parts)
    chip, core = compared['visibility'], compared['fast_core']
    check(chip['stretches'] == 2 and chip['saves_ms'] > 6 and abs(core['saves_ms']) < 2 and core['stretches'] >= 1,
          'the report shows what each one saves: %s and %s ms' % (chip['saves_ms'], core['saves_ms']))
    locks = [row for row in frames['busiest_calls'] if row['call'] == 'd3d8.surface!LockRect']
    left_out = frames['frames_left_out_to_compare']
    check(not frames['errors'] and locks and all(row['waits'] for row in locks), 'the recorder sees the readings, with both in one game')
    check(.3 < left_out/(left_out+frames['frames']) < .5 and frames['work_ms']['p95'] < 10,
          'and two seconds of five stay out of its search for stalls: %d of %d frames' % (left_out, left_out+frames['frames']))
    code = frames['busiest_code'][0]
    check(code['after'].startswith('d3d8.device!CopyRects ') and 2 < code['ms_per_frame'] < 8, "the game's own code has a name and a time: %s" % code)
