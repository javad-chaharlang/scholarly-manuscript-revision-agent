'''Run one already-approved queued task through the installed worker.'''

from scholarly_revision.agent_worker import main


if __name__ == '__main__':
    raise SystemExit(main())
