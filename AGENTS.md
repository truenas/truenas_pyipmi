# Rules for agents

Read `README.md` first. It gives the layout, the API and the check commands.

## Toolchain

- Use Python 3.13 or later.
- The code runs only on Linux. On macOS, run mypy with `--platform linux`.

## Code

- Use only the Python standard library.
- Do not start another program. The purpose of the library is to replace the calls to `ipmitool` and FreeIPMI.
- Keep each file at 500 lines or less. If a file has too many lines, split the code.
- Do not start the name of a module level variable, constant, function or method
  with an underscore.
- Write the name of a module level constant in capitals. A logger and a type alias
  are exceptions.
- Give each module that has public names an `__all__` tuple. Put every name that
  the module defines in it, and every name that other modules import from it.
  Test modules do not need an `__all__` tuple.
- Give each module level variable that is not a string or number constant an
  immutable type. Use a tuple, a frozenset or a MappingProxyType.
- Make each dataclass frozen, slotted and keyword-only.
- Make a function that talks to the BMC take an open file descriptor from the caller.
- Call `ioctl` only in `truenas_pyipmi/transport.py`.
- Put ioctl numbers, network functions, commands and completion codes in
  `truenas_pyipmi/constants.py`. Get the values from the kernel headers or the
  specification and not from memory.
- Keep the code that parses bytes apart from the code that talks to the BMC, so that
  a test can parse bytes without a device.
- Return numbers as numbers. The caller formats them.
- Check the length of each reply before you parse it. A BMC can send a reply that is
  too short.
- Do not write a password to a log or to the message of an error.
- Export the public names of each package from its `__init__.py`. Other projects
  import from the package and not from its modules.
- Inside the library, import a name from the module that defines it and not from a
  package `__init__.py`. This prevents import cycles between packages.
- Do not put a docstring at the top of a module.
- Use absolute imports, also in the same package.
- Use `from __future__ import annotations` in each file. Use `dict`, `list`, `set`
  and `X | None` in annotations.
- Before you rename or remove a public name, search `middleware` and
  `truenas_pyenclosure` for it.

## FreeIPMI

- FreeIPMI has the GPL license and this library has the LGPL license. Do not copy code
  or tables from FreeIPMI, and do not generate tables from its library.
- Write the event text from the IPMI 2.0 specification. It does not have to be the same
  as the text of FreeIPMI, except for the values that `README.md` lists.
- Do not remove a field that middleware needs for a key of its public API. `README.md`
  lists these keys.
- You can run the FreeIPMI tools and compare their output with the output of this
  library.

## Tests

- Do not send a command to a real BMC from `pytest`. Use the recorded replies in
  `tests/fixtures`.
- A check in `tests/hardware` must send only read commands.
- This repository is public. Before you add a fixture, remove serial numbers, host
  names, IP addresses, MAC addresses and user names from it.
- Make sure that each new test finds the problem that it is for. Break the code,
  see the test fail, and then put the code back.
- Before each commit, run `ruff check`, `ruff format --check`, `mypy`,
  `mypy --platform linux` and `pytest`.
- The version in `pyproject.toml` and the version of the first entry in
  `debian/changelog` must be the same.

## Claims

- Check each claim against the source before you write it in code, a comment, a
  commit message or a report.
- Write that a BMC behaves in some way only when you saw it. Name the platform on
  which you saw it.
- When you did not see it, write that you expect it and give the reason.
- Cite the IPMI specification by its section and the kernel by its file.

## Commits

- Write a short subject. Wrap the body at 72 columns.
- Say what changed and why the old behavior was wrong.
- Do not add attribution trailers, tool names or model names.
- Do not use colons, semicolons or em dashes in commit messages and pull
  request descriptions.

## Writing

Use ASD-STE100 Simplified Technical English and plain English in comments, docstrings, commit messages and documentation.

- Write few comments. Write a comment only for complex logic or a decision
  that is not clear.
- Use plain words.
- Use American spelling, such as behavior, color, center and canceled.
- Keep each thought in one complete sentence rather than breaking it into
  short sentences or fragments.
- Do not glue separate thoughts into one sentence with commas, colons or
  semicolons.
- Leave out asides and clauses that the reader does not need.
- Do not repeat what the code says. Leave out history and figures from a
  single run.
