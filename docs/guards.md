# Guard files and the tests that protect them

A guard file is one whose loss would not turn a gate red on its own: the CI
workflow, the release script, the command reference, the changelog and the
README. Each one is listed here with the test that fails if the file loses a
case or disappears, so deleting one is a red build rather than a quiet gap.

| file | what it guards | test that fails without it |
| --- | --- | --- |
| `.github/workflows/ci.yml` | which checks block a build and which only report | `tests/test_docs.py::test_ci_blocks_on_the_checks_it_must_and_only_reports_near_duplicates` |
| `scripts/release.py` | the only path a version tag is written through | `tests/test_release_script.py::test_the_script_is_the_only_tag_path_and_it_says_so` |
| `docs/command-reference.md` | every command a user can type | `tests/test_docs.py::test_every_command_in_the_cli_is_documented` |
| `CHANGELOG.md` | what each release claims it did | `tests/test_docs.py::test_every_command_the_newest_changelog_section_names_is_in_the_parser` |
| `README.md` | how money, voiding and withdrawal behave | `tests/test_docs.py::test_the_readme_documents_the_money_rules` |
| `.test-count` | the floor under the number of tests | `tests/test_guards.py::test_the_number_of_tests_never_falls_below_the_recorded_floor` |
| `src/demurly/__main__.py` | the entry point a user's shell actually runs | `tests/test_entry_point.py::test_the_module_initialises_and_checks_a_ledger` |
| `docs/runbook.md` | how a desk recovers from a mistake | `tests/test_docs.py::test_the_runbook_keeps_its_recovery_steps` |
