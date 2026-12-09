# Contributing to AdaptR4j

Thanks for your interest! Bug reports, questions, and pull requests are welcome.

## Reporting problems and asking questions

Open a [GitHub issue](https://github.com/rajatbarot24/adaptr4j/issues). Please include:

- what you ran (command, scenario, policy menu) and what you expected,
- what happened instead (error messages, the relevant part of `logs/<variant>/queue.log`
  or `run-<tag>.err`),
- your environment (OS, Java, Python, Prometheus versions).

If a result looks too good — for example near-zero p99 under injected latency — please check
the load generator's failure rate as well; the README's "How measurement fooled us" section
explains why.

## Contributing code

1. Fork the repository and create a branch.
2. Set up the environment:
   ```bash
   python -m venv .venv
   .venv/Scripts/pip install -r requirements.txt pytest   # .venv/bin/pip on Linux/macOS
   mvn -q verify                                          # Java services
   ```
3. Make your change and add or update tests in `tests/` (Python) or `service-*/src/test` (Java).
4. Run `pytest -q` and `mvn -q verify`; both must pass. The same checks run in GitHub Actions on
   every pull request.
5. Open a pull request describing the change and why it is needed.

Please keep published experiment data in `logs/v2` and `logs/v3` unchanged; new experiments
should write to a new folder (e.g. `logs/v4`) so the paper's numbers stay reproducible.

## Code of conduct

Be respectful and constructive. Harassment or discriminatory behaviour is not tolerated.
