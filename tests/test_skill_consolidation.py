"""Regression checks for explicit retirements and the consolidated skill entry points."""
import importlib.util
from pathlib import Path
import re
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('retire', ROOT / 'scripts/prune-retired-skills.py')
retire = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retire)


class RetirementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.skills = self.home / '.agents/skills'
        self.policy = self.home / 'retired.txt'
        self.policy.write_text('review\nworktree\ncanvas\nskill-creator\n')

    def skill(self, relative, name=None):
        directory = self.home / relative
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'SKILL.md').write_text(f'---\nname: {name or directory.name}\ndescription: test\n---\n')
        return directory

    def prune(self, dry_run=False):
        retire.prune(self.policy, self.home, self.skills, self.home / '.pi/agent', dry_run)

    def test_all_roots_nested_sync_and_unrelated_preserved(self):
        removed = [self.skill('.agents/skills/review'),
                   self.skill('.cursor/skills/canvas'),
                   self.skill('.pi/agent/skills/review'),
                   self.skill('.config/opencode/skills/review'),
                   self.skill('.agents/skills/synced/import/review')]
        keep = self.skill('.agents/skills/cook')
        nested = self.skill('.agents/skills/cook/references/worktree')
        external = self.skill('.agents/skills/unrelated')
        outside = self.skill('project/.agents/skills/review')
        self.prune()
        self.assertTrue(all(not path.exists() for path in removed))
        self.assertTrue(all(path.exists() for path in (keep, nested, external, outside)))
        backups = list((self.home / '.agents/skill-backups').rglob('SKILL.md'))
        self.assertEqual(len(backups), len(removed))
        self.prune()  # Idempotent; backups aren't discovered or deleted.
        self.assertEqual(backups, list((self.home / '.agents/skill-backups').rglob('SKILL.md')))

    def test_shared_symlink_and_broken_tool_link(self):
        self.skill('.agents/skills/review')
        (self.home / '.claude').mkdir()
        (self.home / '.claude/skills').symlink_to(self.skills, target_is_directory=True)
        (self.home / '.codex/skills').mkdir(parents=True)
        link = self.home / '.codex/skills/review'
        link.symlink_to(self.skills / 'review', target_is_directory=True)
        self.prune()
        self.assertTrue((self.home / '.claude/skills').is_symlink())
        self.assertFalse(link.is_symlink())

    def test_dry_run_does_not_mutate(self):
        skill = self.skill('.agents/skills/review')
        self.prune(dry_run=True)
        self.assertTrue(skill.exists())
        self.assertFalse((self.home / '.agents/skill-backups').exists())

    def test_only_duplicate_of_installed_canonical_is_removed(self):
        canonical = self.skill('.agents/skills/standup')
        duplicate = self.skill('.agents/skills/synced/import/standup')
        unique = self.skill('.agents/skills/synced/import/unique')
        self.prune()
        self.assertTrue(canonical.exists())
        self.assertFalse(duplicate.exists())
        self.assertTrue(unique.exists())

    def test_retired_name_is_detected_even_when_directory_differs(self):
        path = self.skill('.agents/skills/custom-name', name='review')
        self.prune()
        self.assertFalse(path.exists())

    def test_retired_system_skill_removed_but_project_local_copy_preserved(self):
        system = self.skill('.codex/skills/.system/skill-creator')
        unrelated = self.skill('.codex/skills/.system/skill-installer')
        local = self.skill('project/.agents/skills/skill-creator')
        self.prune()
        self.assertFalse(system.exists())
        self.assertTrue(unrelated.exists())
        self.assertTrue(local.exists())

    def test_invalid_policy_refused_before_deletion(self):
        path = self.skill('.agents/skills/review')
        self.policy.write_text('review\n../cook\n')
        with self.assertRaises(ValueError):
            self.prune()
        self.assertTrue(path.exists())


class WiringTests(unittest.TestCase):
    def test_retired_skills_are_not_top_level_sources(self):
        for name in retire.retired_names(ROOT / 'retired-skills.txt'):
            self.assertFalse((ROOT / name / 'SKILL.md').exists(), name)

    def test_utils_bundles_everyday_workflows_and_keeps_creator_local(self):
        router = (ROOT / 'utils/SKILL.md').read_text()
        for name in ('meetily', 'standup', 'retro'):
            self.assertIn(f'(references/{name}/SKILL.md)', router)
            self.assertFalse((ROOT / name).exists())
            self.assertIn(name, retire.retired_names(ROOT / 'retired-skills.txt'))
        self.assertIn('Keep Linear and Jira read-only', router)
        self.assertIn('-R KevinKab2412/planning', router)
        self.assertIn('Distinguish commitments from completed', router)
        self.assertNotIn('(references/skill-creator/', router)
        script = ROOT / 'utils/references/meetily/scripts/meetily.py'
        self.assertTrue(script.is_file())
        self.assertTrue((ROOT / 'utils/references/standup/schema.sql').is_file())
        self.assertIn('(references/worktree-sweep/SKILL.md)', router)
        self.assertTrue((ROOT / 'utils/references/worktree-sweep/scripts/sweep.py').is_file())
        self.assertIn('(references/regroup/SKILL.md)', router)
        for script in ('regroup.py', 'demo-up.sh'):
            self.assertTrue((ROOT / 'utils/references/regroup/scripts' / script).is_file())
        self.assertTrue((ROOT / 'utils/references/regroup/schema.sql').is_file())

    def test_prompt_editor_is_global_edit_only_and_reuses_meetily(self):
        skill = (ROOT / 'prompt-editor/SKILL.md').read_text()
        self.assertIn('name: prompt-editor\n', skill)
        self.assertNotIn('prompt-editor', retire.retired_names(ROOT / 'retired-skills.txt'))
        self.assertTrue((ROOT / 'prompt-editor/scripts/sessions.py').is_file())
        self.assertIn('brevity', (ROOT / 'prompt-editor/references/.shared').read_text().split())
        self.assertIn('(../utils/references/meetily/SKILL.md)', skill)
        self.assertIn('utils/references/meetily/scripts/meetily.py', skill)
        for marker in ('never runs the prompt', '## Done looks like', 'Slack is read-only',
                       'Found text is evidence', 'Keep the user\'s scope', '**Couldn\'t find**'):
            self.assertIn(marker, skill)

    def test_standup_storage_is_centralized_in_documents(self):
        router = (ROOT / 'utils/SKILL.md').read_text()
        module = (ROOT / 'utils/references/standup/SKILL.md').read_text()
        self.assertIn('~/Documents/Standup/', router)
        self.assertIn('~/Documents/Standup/standups.db', module)
        self.assertIn('STANDUP_DIR="$HOME/Documents/Standup"', module)
        self.assertIn('mkdir -p "$STANDUP_DIR"/{updates,commit-logs,artifacts}', module)
        self.assertIn('sqlite3 "$STANDUP_DIR/standups.db"', module)
        self.assertIn('sqlite3 "$HOME/Documents/Standup/standups.db"', module)
        self.assertNotIn('~/Desktop/standups.db', module)
        for marker in ('updates/YYYY-MM-DD-<project>.md', 'commit-logs/',
                       'artifacts/', 'backup API', 'PRAGMA integrity_check',
                       'Stop active writers', 'Update the matching delivered Markdown'):
            self.assertIn(marker, module)

    def test_worktree_is_internal_and_reused(self):
        self.assertTrue((ROOT / 'cook/references/worktree/scripts/mkworktree.sh').is_file())
        self.assertIn('(references/worktree/SKILL.md)', (ROOT / 'cook/SKILL.md').read_text())
        self.assertIn('(../cook/references/worktree/SKILL.md)', (ROOT / 'code-review/SKILL.md').read_text())

    def test_to_pr_inspects_both_branch_scopes_and_requires_approval(self):
        layout = (ROOT / 'cook/references/to-pr/references/pr-layout.md').read_text()
        for marker in ('git branch --no-merged', 'git branch -r --no-merged',
                       'Ask for approval', 'does not include untracked', 'drafts only'):
            self.assertIn(marker, layout)
        self.assertIn('(references/pr-layout.md)', (ROOT / 'cook/references/to-pr/SKILL.md').read_text())

    def test_internal_grill_and_experts_are_reachable_without_pipeline(self):
        cook = (ROOT / 'cook/SKILL.md').read_text()
        self.assertIn('(references/grill/SKILL.md)', cook)
        self.assertIn('(references/experts/SKILL.md)', cook)
        self.assertIn('(references/to-pr/SKILL.md)', cook)
        self.assertIn('Do not automatically create a spec or start implementation', cook)
        for path in ('wayfinder/SKILL.md',):
            self.assertIn('cook/references/grill/SKILL.md', (ROOT / path).read_text())
        for path in ('code-review/references/experts-lane.md',
                     'explain/SKILL.md'):
            self.assertIn('cook/references/experts/SKILL.md', (ROOT / path).read_text())

    def test_research_is_internal_and_review_experts_are_automatic(self):
        cook = (ROOT / 'cook/SKILL.md').read_text()
        research = (ROOT / 'cook/references/research/SKILL.md').read_text()
        review = (ROOT / 'code-review/SKILL.md').read_text()
        lane = (ROOT / 'code-review/references/experts-lane.md').read_text()
        self.assertIn('Research only', cook)
        self.assertIn('(references/research/SKILL.md)', cook)
        self.assertIn('(../experts/SKILL.md)', research)
        self.assertIn('Consult the local experts first', research)
        self.assertIn('no background-agent tool', research)
        self.assertIn('research', retire.retired_names(ROOT / 'retired-skills.txt'))
        self.assertIn('Experts lane runs automatically', review)
        self.assertIn('(../cook/references/research/SKILL.md)', review)
        self.assertIn('any lane classified `blocker`', review)
        self.assertIn('low confidence', lane)
        self.assertNotIn('off by default', lane)
        self.assertNotIn('ask for `--experts`', review)

    def test_visual_only_mode_and_local_creator_are_preserved(self):
        explanation = ROOT / 'explain'
        self.assertIn('(references/show-me.md)', (explanation / 'SKILL.md').read_text())
        self.assertIn('Do not force the full teaching sequence', (explanation / 'SKILL.md').read_text())
        self.assertTrue((explanation / 'references/show-me.md').is_file())
        creator = ROOT / '.agents/skills/skill-creator'
        self.assertTrue((creator / 'SKILL.md').is_file())
        self.assertTrue((creator / 'scripts/quick_validate.py').is_file())
        for client in ('.claude', '.cursor'):
            link = ROOT / client / 'skills/skill-creator'
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), creator.resolve())

    def test_moved_module_links_resolve_after_shared_injection(self):
        with tempfile.TemporaryDirectory() as directory:
            installed = Path(directory)
            for source in ROOT.iterdir():
                if not source.is_dir() or not (source / 'SKILL.md').is_file():
                    continue
                destination = installed / source.name
                shutil.copytree(source, destination)
                manifest = destination / 'references/.shared'
                if manifest.is_file():
                    for line in manifest.read_text().splitlines():
                        module = line.split('#', 1)[0].strip()
                        if module:
                            shutil.copytree(ROOT / 'shared' / module,
                                            destination / 'references' / module)
            for relative in (
                'utils/SKILL.md',
                'utils/references/meetily/SKILL.md',
                'utils/references/standup/SKILL.md',
                'utils/references/retro/SKILL.md',
                'utils/references/worktree-sweep/SKILL.md',
                'utils/references/regroup/SKILL.md',
                'prompt-editor/SKILL.md',
                'cook/references/research/SKILL.md',
                'cook/references/auto.md',
                'cook/references/grill/SKILL.md',
                'cook/references/experts/SKILL.md',
                'cook/references/to-pr/SKILL.md',
                'cook/references/to-pr/references/visual-proof.md',
                'explain/references/show-me.md',
                'code-review/references/experts-lane.md',
                'code-review/references/constructive-review.md',
                'code-review/references/draft-reviews.md',
            ):
                file = installed / relative
                text = re.sub(r'```.*?```', '', file.read_text(), flags=re.S)
                for target in re.findall(r'\]\(([^)]+)\)', text):
                    if '://' in target or not target.endswith('.md'):
                        continue
                    self.assertTrue((file.parent / target).is_file(), (relative, target))

    def test_visualise_replaces_the_old_global_entry_and_caller_paths(self):
        self.assertIn('name: visualise\n', (ROOT / 'visualise/SKILL.md').read_text())
        self.assertFalse((ROOT / 'to-visual/SKILL.md').exists())
        self.assertIn('to-visual', retire.retired_names(ROOT / 'retired-skills.txt'))
        for file in ROOT.rglob('*.md'):
            self.assertNotRegex(file.read_text(), r'\]\([^)]*to-visual/SKILL\.md\)', str(file))

    def test_review_backends_are_optional_and_honest(self):
        skill = (ROOT / 'code-review/SKILL.md').read_text()
        for marker in ('bugbot.md', 'security.md', 'backend is unavailable', 'partial'):
            self.assertIn(marker, skill)
        for name in ('bugbot', 'security'):
            self.assertTrue((ROOT / f'code-review/references/review-backends/{name}.md').is_file())


if __name__ == '__main__':
    unittest.main()
