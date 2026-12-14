"""Contract tests for the worktrees of workers, against real git repositories.

Each test gets a repository of its own and checks the result with plain git, not with the module
that made it: a worktree is git's own state, so git is the instrument that reads it back.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from braid import worktrees

ROOT = Path(__file__).resolve().parent.parent


def git(*args, cwd) -> str:
    done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def commit(cwd, message: str) -> str:
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", message, cwd=cwd)
    return git("rev-parse", "HEAD", cwd=cwd).strip()


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="braid-worktrees-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.tmp = Path(folder).resolve()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        (self.repo / "a.txt").write_text("one\n", encoding="utf-8")
        git("init", "-q", "-b", "main", cwd=self.repo)
        git("add", "a.txt", cwd=self.repo)
        commit(self.repo, "init")

    def braid(self, *args, env=None, cwd=None):
        return subprocess.run(
            [sys.executable, "-m", "braid", *args],
            cwd=cwd or ROOT,
            env=env or os.environ,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def create(self, path, branch, *args):
        done = self.braid("worktrees", "create", str(path), "--branch", branch, "--repo", str(self.repo), *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def registered(self) -> str:
        return git("worktree", "list", "--porcelain", cwd=self.repo)

    def test_create_adds_a_tree_on_a_new_branch(self):
        tree = self.tmp / "wt"
        self.create(tree, "worker/w1/first")
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=tree).strip(), "worker/w1/first")
        self.assertEqual((tree / "a.txt").read_text(encoding="utf-8"), "one\n")
        self.assertTrue((tree / ".git").is_file())  # a worktree's .git points back, it is not a clone
        self.assertIn(f"worktree {tree}", self.registered())

    def test_create_starts_from_the_base(self):
        first = git("rev-parse", "HEAD", cwd=self.repo).strip()
        (self.repo / "b.txt").write_text("two\n", encoding="utf-8")
        git("add", "b.txt", cwd=self.repo)
        commit(self.repo, "second")
        tree = self.tmp / "wt"
        self.create(tree, "worker/w1/old", "--base", first)
        self.assertEqual(git("rev-parse", "HEAD", cwd=tree).strip(), first)
        self.assertFalse((tree / "b.txt").exists())

    def test_create_refuses_a_path_that_is_not_empty(self):
        tree = self.tmp / "wt"
        tree.mkdir()
        (tree / "x").write_text("x", encoding="utf-8")
        done = self.braid("worktrees", "create", str(tree), "--branch", "worker/w1/x", "--repo", str(self.repo))
        self.assertEqual(done.returncode, 1)
        self.assertIn("not empty", done.stderr)

    def test_create_refuses_a_branch_that_exists(self):
        done = self.braid("worktrees", "create", str(self.tmp / "wt"), "--branch", "main", "--repo", str(self.repo))
        self.assertEqual(done.returncode, 1)
        self.assertIn("already exists", done.stderr)

    def test_list_shows_the_group(self):
        self.create(self.tmp / "one", "worker/w1/one")
        self.create(self.tmp / "two", "worker/w1/two")
        done = self.braid("worktrees", "list", "--repo", str(self.repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"{self.repo} main", done.stdout)
        self.assertIn(f"{self.tmp / 'one'} worker/w1/one", done.stdout)
        self.assertIn(f"{self.tmp / 'two'} worker/w1/two", done.stdout)

    def test_list_json_is_an_object_by_path(self):
        self.create(self.tmp / "wt", "worker/w1/json")
        done = self.braid("--json", "worktrees", "list", "--repo", str(self.repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        trees = json.loads(done.stdout)
        self.assertEqual(trees[str(self.repo)]["branch"], "main")
        self.assertEqual(trees[str(self.tmp / "wt")]["branch"], "worker/w1/json")
        self.assertTrue(trees[str(self.tmp / "wt")]["head"])

    def test_list_defaults_to_this_directory(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        done = self.braid("worktrees", "list", cwd=self.repo, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"{self.repo} main", done.stdout)

    def test_list_refuses_a_directory_that_is_not_a_repository(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        done = self.braid("worktrees", "list", "--repo", str(plain))
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"No git repository at {plain}", done.stderr)

    def test_remove_ends_the_tree_and_keeps_the_branch(self):
        tree = self.tmp / "wt"
        self.create(tree, "worker/w1/gone")
        done = self.braid("worktrees", "remove", str(tree), "--repo", str(self.repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(tree.exists())
        self.assertNotIn(f"worktree {tree}", self.registered())
        self.assertIn("worker/w1/gone", git("branch", "--list", cwd=self.repo))

    def test_remove_refuses_an_unregistered_path(self):
        done = self.braid("worktrees", "remove", str(self.tmp / "ghost"), "--repo", str(self.repo))
        self.assertEqual(done.returncode, 1)
        self.assertIn("No worktree at", done.stderr)

    def test_remove_refuses_changes_without_force(self):
        tree = self.tmp / "wt"
        self.create(tree, "worker/w1/dirty")
        (tree / "a.txt").write_text("changed\n", encoding="utf-8")
        refused = self.braid("worktrees", "remove", str(tree), "--repo", str(self.repo))
        self.assertEqual(refused.returncode, 1)
        self.assertTrue(tree.exists())
        forced = self.braid("worktrees", "remove", str(tree), "--repo", str(self.repo), "--force")
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertFalse(tree.exists())

    def test_remove_prunes_a_tree_whose_directory_is_gone(self):
        tree = self.tmp / "wt"
        self.create(tree, "worker/w1/hand")
        shutil.rmtree(tree)
        done = self.braid("worktrees", "remove", str(tree), "--repo", str(self.repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn(str(tree), self.registered())


class SlugTests(unittest.TestCase):
    def test_slug_is_branch_safe(self):
        self.assertEqual(worktrees.slug("w1226-a0lite-worktrees"), "w1226-a0lite-worktrees")
        self.assertEqual(worktrees.slug("my tree.v2"), "my-tree-v2")
        self.assertEqual(worktrees.slug("..."), "worker")


if __name__ == "__main__":
    unittest.main()
