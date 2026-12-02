"""The prompt-editor session search, run through its real entry point against fixture stores."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'prompt-editor/scripts/sessions.py'


def write(path, records, compact=True):
    """Write a JSONL transcript. Stores differ on spacing, so both styles are exercised."""
    path.parent.mkdir(parents=True, exist_ok=True)
    separators = (',', ':') if compact else None
    path.write_text(''.join(json.dumps(r, separators=separators) + '\n' for r in records))
    return path


def text(value, kind='text'):
    return [{'type': kind, 'text': value}]


class SessionSearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

        project = self.home / '.claude/projects/-work-app'
        self.claude = write(project / 'aaaa1111-claude.jsonl', [
            {'type': 'queue-operation', 'operation': 'enqueue'},
            {'type': 'user', 'cwd': '/work/app', 'timestamp': '2026-12-01T15:00:00.000Z',
             'message': {'role': 'user', 'content': 'fix the zebra importer'}},
            {'type': 'user', 'isMeta': True, 'message': {'role': 'user', 'content': 'zebra skill body'}},
            {'type': 'user', 'timestamp': '2026-12-01T15:01:00.000Z', 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'content': text('zebra traceback line')}]}},
            {'type': 'assistant', 'timestamp': '2026-12-01T15:02:00.000Z', 'message': {'role': 'assistant', 'content': [
                {'type': 'thinking', 'thinking': 'zebra private thought'},
                {'type': 'text', 'text': 'The zebra importer fails on empty rows in imports/zebra.py.'},
                {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'grep zebra'}}]}},
            {'type': 'user', 'timestamp': '2026-12-01T15:03:00.000Z', 'message': {'role': 'user', 'content':
                '<system-reminder>zebra reminder</system-reminder>ship the giraffe fix too'}},
            {'type': 'custom-title', 'customTitle': 'Zebra importer fix'},
        ])
        write(project / 'aaaa1111-claude/subagents/agent-x.jsonl', [
            {'type': 'user', 'cwd': '/work/app', 'message': {'role': 'user', 'content': 'zebra subagent brief'}}])

        day = self.home / '.codex/sessions/2026/12/01'
        self.codex = write(day / 'rollout-2026-12-01T10-00-00-bbbb2222-codex.jsonl', [
            {'type': 'session_meta', 'payload': {'id': 'bbbb2222-codex', 'cwd': '/work/api', 'source': 'vscode'}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': text(
                '# AGENTS.md instructions\n<INSTRUCTIONS>zebra rules</INSTRUCTIONS>', 'input_text')}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': text(
                '<environment_context>zebra env</environment_context>', 'input_text')}},
            {'type': 'response_item', 'timestamp': '2026-12-01T16:00:00.000Z', 'payload': {
                'type': 'message', 'role': 'user', 'content': text('why does the zebra job fail', 'input_text')}},
            {'type': 'response_item', 'timestamp': '2026-12-01T16:01:00.000Z', 'payload': {
                'type': 'message', 'role': 'assistant', 'content': text('The zebra job times out.', 'output_text')}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'content': text(
                '[external_agent_tool_call: Bash]\ninput: zebra imported call', 'output_text')}},
            {'type': 'response_item', 'payload': {'type': 'function_call_output', 'output': 'zebra log line'}},
        ], compact=False)
        write(day / 'rollout-2026-12-01T11-00-00-eeee5555-codex.jsonl', [
            {'type': 'session_meta', 'payload': {'id': 'eeee5555-codex', 'cwd': '/work/api',
                                                 'source': {'subagent': {'other': 'guardian'}}}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                  'content': text('zebra guardian review', 'input_text')}}])
        for thread, said in (('ffff6666-codex', 'okapi copied turn'), ('gggg7777-codex', 'okapi orphan import')):
            write(day / f'rollout-2026-12-01T12-00-00-{thread}.jsonl', [
                {'type': 'session_meta', 'payload': {'id': thread, 'cwd': '/work/api', 'source': 'vscode'}},
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                      'content': text(said, 'input_text')}}])
        (self.home / '.codex/external_agent_session_imports.json').write_text(json.dumps({'records': [
            {'imported_thread_id': 'ffff6666-codex', 'source_path': str(self.claude)},
            {'imported_thread_id': 'gggg7777-codex', 'source_path': str(self.home / 'gone.jsonl')}]}))
        write(self.home / '.codex/session_index.jsonl', [
            {'id': 'bbbb2222-codex', 'thread_name': 'Old name'},
            {'id': 'bbbb2222-codex', 'thread_name': 'Zebra job'}])

        self.pi = write(self.home / '.pi/agent/sessions/--work-pi--/2026-12-01T00-00-00-000Z_cccc3333-pi.jsonl', [
            {'type': 'session', 'id': 'cccc3333-pi', 'cwd': '/work/pi'},
            {'type': 'message', 'timestamp': '2026-12-01T17:00:00.000Z',
             'message': {'role': 'user', 'content': text('zebra question for pi')}},
            {'type': 'message', 'message': {'role': 'toolResult', 'content': text('zebra pi tool output')}},
            {'type': 'session_info', 'name': 'Pi zebra chat'},
        ], compact=False)

        transcripts = self.home / '.cursor/projects/work-cursor/agent-transcripts/dddd4444-cursor'
        self.cursor = write(transcripts / 'dddd4444-cursor.jsonl', [
            {'role': 'user', 'message': {'content': text('<user_query>\nzebra in cursor\n</user_query>')}},
            {'role': 'assistant', 'message': {'content': text('Looking at the zebra code.')}},
            {'type': 'turn_ended', 'status': 'success'}])
        write(transcripts / 'subagents/sub.jsonl', [
            {'role': 'user', 'message': {'content': text('zebra cursor subagent')}}])

    def run_script(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                                env={**os.environ, 'AGENT_SESSIONS_HOME': str(self.home)})
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout if ok else result

    def test_search_reads_the_conversation_in_every_store(self):
        out = self.run_script('search', 'zebra')
        self.assertIn('4 sessions mention zebra', out)
        self.assertIn('claude 1, codex 4, pi 1, cursor 1', out)
        for expected in ('Zebra importer fix', 'cwd /work/app', 'fix the zebra importer',
                         'Zebra job', 'cwd /work/api', 'why does the zebra job fail',
                         'Pi zebra chat', 'cwd /work/pi', 'zebra question for pi',
                         'cwd work-cursor', 'zebra in cursor', 'id dddd4444-cursor'):
            self.assertIn(expected, out)
        for left_out in ('zebra reminder', 'zebra skill body', 'private thought', 'traceback', 'zebra rules',
                         'zebra env', 'imported call', 'log line', 'pi tool output', 'subagent', 'guardian',
                         'Old name', 'user_query'):
            self.assertNotIn(left_out, out)

    def test_tool_output_and_subagents_are_opt_in(self):
        tools = self.run_script('search', 'zebra', '--tools', '--snippets', '9')
        for expected in ('zebra traceback line', 'zebra log line', 'zebra pi tool output', 'zebra imported call'):
            self.assertIn(expected, tools)
        subagents = self.run_script('search', 'zebra', '--subagents')
        self.assertIn('7 sessions mention zebra', subagents)
        for expected in ('zebra subagent brief', 'zebra guardian review', 'zebra cursor subagent'):
            self.assertIn(expected, subagents)

    def test_terms_are_alternatives_unless_all_is_passed(self):
        either = self.run_script('search', 'ZEBRA', 'giraffe')
        self.assertIn('4 sessions mention', either)
        self.assertLess(either.index('Zebra importer fix'), either.index('Pi zebra chat'))  # two terms rank first
        both = self.run_script('search', 'zebra', 'giraffe', '--all')
        self.assertIn('1 sessions mention', both)
        self.assertIn('ship the giraffe fix too', both)

    def test_filters_by_age_store_and_folder(self):
        old = time.time() - 40 * 86400
        os.utime(self.pi, (old, old))
        self.assertNotIn('Pi zebra chat', self.run_script('search', 'zebra'))
        self.assertIn('Pi zebra chat', self.run_script('search', 'zebra', '--days', '60'))
        only_codex = self.run_script('search', 'zebra', '--store', 'codex')
        self.assertIn('1 sessions mention', only_codex)
        self.assertIn('Zebra job', only_codex)
        self.assertIn('1 sessions mention', self.run_script('search', 'zebra', '--cwd', 'work/app'))

    def test_show_resolves_an_id_prefix_and_windows_on_a_term(self):
        out = self.run_script('show', 'aaaa1111')
        self.assertIn('Zebra importer fix', out)
        self.assertIn('fails on empty rows in imports/zebra.py', out)
        self.assertIn('ship the giraffe fix too', out)
        self.assertNotIn('traceback', out)
        windowed = self.run_script('show', 'aaaa1111', '--grep', 'giraffe', '--context', '0')
        self.assertIn('1 of 3 turns', windowed)
        self.assertNotIn('fix the zebra importer', windowed)
        self.assertIn('zebra traceback line', self.run_script('show', str(self.claude), '--tools'))
        self.assertIn('zebra guardian review', self.run_script('show', 'eeee5555'))
        missing = self.run_script('show', 'nope', ok=False)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn('No session matches', missing.stderr)

    def test_codex_copy_is_skipped_while_its_original_is_on_disk(self):
        out = self.run_script('search', 'okapi')
        self.assertIn('1 sessions mention okapi', out)
        self.assertIn('okapi orphan import', out)
        self.assertIn('(imported; original gone)', out)
        self.assertNotIn('okapi copied turn', out)
        self.assertNotIn('okapi copied turn', self.run_script('recent'))
        shown = self.run_script('show', 'ffff6666')
        self.assertIn(f'imported copy of {self.claude}', shown)
        self.assertIn('okapi copied turn', shown)

    def test_exclude_drops_sessions_by_id_prefix(self):
        out = self.run_script('search', 'zebra', '--exclude', 'aaaa1111', '--exclude', 'cccc')
        self.assertIn('2 sessions mention zebra', out)
        self.assertNotIn('Zebra importer fix', out)
        self.assertNotIn('Pi zebra chat', out)
        self.assertNotIn('Zebra importer fix', self.run_script('recent', '--exclude', 'aaaa1111'))

    def test_show_cuts_the_middle_of_a_long_turn_and_keeps_both_ends(self):
        answer = 'OPENING ' + 'x' * 4000 + ' MIDDLE ' + 'y' * 4000 + ' CONCLUSION'
        write(self.home / '.claude/projects/-work-app/hhhh8888-claude.jsonl', [
            {'type': 'assistant', 'message': {'role': 'assistant', 'content': text(answer)}}])
        cut = self.run_script('show', 'hhhh8888')
        for expected in ('OPENING', 'CONCLUSION', 'characters cut'):
            self.assertIn(expected, cut)
        self.assertNotIn('MIDDLE', cut)
        self.assertIn('MIDDLE', self.run_script('show', 'hhhh8888', '--chars', '0'))

    def test_recent_lists_newest_first_with_the_first_prompt(self):
        now = time.time()
        for age, path in enumerate((self.cursor, self.pi, self.codex, self.claude)):
            os.utime(path, (now - age * 60, now - age * 60))
        out = self.run_script('recent')
        order = [out.index(marker) for marker in ('zebra in cursor', 'Pi zebra chat', 'Zebra job', 'Zebra importer fix')]
        self.assertEqual(order, sorted(order))
        self.assertIn('first prompt: fix the zebra importer', out)
        self.assertNotIn('guardian', out)


if __name__ == '__main__':
    unittest.main()
