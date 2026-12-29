## [1.1.9] - 2026-12-29

### 🐛 Bug Fixes

- *(progress)* Align inputs after unknown durations (#48)
- *(progress)* Reject overlapping runs (#49)

### ⚙️ Miscellaneous Tasks

- *(release)* Bump version to 1.1.9
## [1.1.8] - 2026-12-28

### 🐛 Bug Fixes

- *(progress)* Report progress at quiet log levels (#46)

### ⚙️ Miscellaneous Tasks

- *(release)* Bump version to 1.1.8
## [1.1.7] - 2026-12-27

### 🐛 Bug Fixes

- *(progress)* Stop iterators on explicit cancellation (#43)
- *(progress)* Clean up failed graceful stops

### ⚙️ Miscellaneous Tasks

- *(release)* Bump version to 1.1.7
## [1.1.6] - 2026-12-27

### 🐛 Bug Fixes

- *(progress)* Reset state between runs (#40)
- *(progress)* Preserve zero duration override behavior

### 📚 Documentation

- *(contributors)* Credit 42potatohead for code and tests

### ⚙️ Miscellaneous Tasks

- *(ci)* Restrict workflow permissions and pin actions
- *(release)* Bump version to 1.1.6
## [1.1.5] - 2026-12-26

### 🐛 Bug Fixes

- *(progress)* Parse fractional timestamps (#38)

### 📚 Documentation

- *(readme)* Center project icon artwork

### ⚙️ Miscellaneous Tasks

- Update pre-commit config
- *(ci)* Publish releases to PyPI with OIDC
- Bump version to 1.1.5
## [1.1.4] - 2026-10-11

### 🐛 Bug Fixes

- *(deps)* Update dependencies with known vulnerabilities

### 💼 Other

- *(deps)* Bump pygments from 2.19.2 to 2.20.0
- *(deps)* Bump urllib3 from 2.5.0 to 2.6.3
- *(deps)* Bump urllib3 from 2.6.3 to 2.7.0

### 📚 Documentation

- *(readme)* Add centered project icon

### ⚙️ Miscellaneous Tasks

- Require Python 3.10 and support Python 3.15
- Bump version to 1.1.4
## [1.1.3] - 2026-03-30

### ⚙️ Miscellaneous Tasks

- Replace mypy with ty for type checking
- *(build)* Relax uv_build upper bound to <1.0.0
- Bump version to 1.1.3
## [1.1.2] - 2026-02-07

### 💼 Other

- Remove upper constraint on uv_build, fixes #32

### ⚙️ Miscellaneous Tasks

- Bump version to 1.1.2
## [1.1.1] - 2026-01-13

### 🐛 Bug Fixes

- Handle dry run with missing tool path

### ⚙️ Miscellaneous Tasks

- Bump version to 1.1.1
## [1.1.0] - 2026-01-13

### 🚀 Features

- Add --ffprobe-path option

### ⚙️ Miscellaneous Tasks

- Update support to python 3.15
- Test only Python 3.9 and 3.15
- Bump version to 1.1.0

### ◀️ Revert

- Use Python 3.14 instead of 3.15
## [1.0.5] - 2025-11-09

### 💼 Other

- Loosen uv_build version constraints, fixes #32

### ⚙️ Miscellaneous Tasks

- Remove gitchangelog files
- Bump version to 1.0.5
## [1.0.4] - 2025-10-17

### 🐛 Bug Fixes

- Do not set bar position

### 💼 Other

- Remove deprecated license classifier (#30)

### ⚙️ Miscellaneous Tasks

- Add commitizen for conventional commits
- Fix .pre-commit-config.yaml formatting
- Add python 3.14 support
- Bump version to 1.0.4
## [1.0.3] - 2025-09-01

### 📚 Documentation

- Add @AlexanderS as a contributor
## [1.0.2] - 2025-08-21

### 🧪 Testing

- Fix async cleanup after exception test
## [0.12.0] - 2025-03-28

### 📚 Documentation

- Add @scufre as a contributor
## [0.11.3] - 2024-12-11

### 🐛 Bug Fixes

- Clear and print progress when tqdm is not available
## [0.11.2] - 2024-12-10

### ⚙️ Miscellaneous Tasks

- One-liner progress when tqdm is not available
## [0.10.0] - 2024-11-18

### 🐛 Bug Fixes

- Ensure percentage is always in float
## [0.9.1] - 2024-09-16

### 🐛 Bug Fixes

- The logic of the option --progress-only
## [0.9.0] - 2024-09-16

### 📚 Documentation

- Add @LaunchLee as a contributor

### ⚙️ Miscellaneous Tasks

- Add an option to print progress only in cli usage
## [0.7.9] - 2024-08-14

### 📚 Documentation

- Add @ammgws as a contributor

### ⚙️ Miscellaneous Tasks

- Remove unused dependency
## [0.7.4] - 2023-05-06

### 🐛 Bug Fixes

- Round percentage numbers
## [0.7.1] - 2023-02-24

### 🚀 Features

- *(ffprobe)* FEAT-0001 try to get duration by ffprobe in case if loglevel=error

### 📚 Documentation

- Add @kskadart as a contributor
## [0.6.0] - 2022-12-17

### 📚 Documentation

- Add @slhck as a contributor
- Add @WyattBlue as a contributor
## [0.0.2] - 2021-03-06
