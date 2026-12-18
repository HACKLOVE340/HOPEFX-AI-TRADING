"""Setup must not orphan active workers or duplicate audit handlers."""

import subprocess
import sys
import textwrap


def _run_isolated(script, tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(script), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_second_setup_leaves_existing_workers_and_audit_handler_untouched(tmp_path):
    _run_isolated(
        """
        import logging, pathlib, sys
        from infrastructure.logging import HOPEFXLogger

        path = pathlib.Path(sys.argv[1])
        manager = HOPEFXLogger()
        manager.setup(log_dir=str(path), app_name='first', async_mode=True, enable_console=False)
        root = logging.getLogger()
        audit = logging.getLogger('hopefx.audit')
        before_root, before_audit = list(root.handlers), list(audit.handlers)
        workers = list(manager._async_handlers)
        assert workers and all(h.get_stats()['worker_alive'] for h in workers)
        manager.audit('before', {})
        try:
            manager.setup(log_dir=str(path), app_name='second', async_mode=True, enable_console=False)
        except RuntimeError as exc:
            assert 'restart the process' in str(exc)
        else:
            raise AssertionError('reconfiguration should be refused')
        assert root.handlers == before_root
        assert audit.handlers == before_audit
        assert manager._async_handlers == workers
        assert all(h.get_stats()['worker_alive'] for h in workers)
        assert not (path / 'second.log').exists()
        manager.audit('after', {})
        assert manager.shutdown()
        audit_output = (path / 'first_audit.log').read_text()
        assert audit_output.count('AUDIT: before') == 1
        assert audit_output.count('AUDIT: after') == 1
        assert all(not h.get_stats()['worker_alive'] for h in workers)
        """,
        tmp_path,
    )


def test_partially_failed_setup_refuses_retry_without_replacing_handlers(tmp_path):
    _run_isolated(
        """
        import logging, sys
        from unittest.mock import patch
        from infrastructure.logging import HOPEFXLogger

        manager = HOPEFXLogger()
        original = logging.handlers.RotatingFileHandler
        calls = []
        def failing_constructor(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise OSError('injected error-handler failure')
            return original(*args, **kwargs)
        with patch('logging.handlers.RotatingFileHandler', side_effect=failing_constructor):
            try:
                manager.setup(log_dir=sys.argv[1], enable_console=False)
            except OSError:
                pass
            else:
                raise AssertionError('injected initial setup should fail')
        root_before = list(logging.getLogger().handlers)
        workers = list(manager._async_handlers)
        assert len(workers) == 1 and workers[0].get_stats()['worker_alive']
        try:
            manager.setup(log_dir=sys.argv[1], enable_console=False)
        except RuntimeError as exc:
            assert 'restart the process' in str(exc)
        else:
            raise AssertionError('unsafe retry should be refused')
        assert logging.getLogger().handlers == root_before
        assert manager._async_handlers == workers
        assert manager.shutdown()
        """,
        tmp_path,
    )


def test_simultaneous_setups_only_admit_one_attempt(tmp_path):
    _run_isolated(
        """
        import pathlib, sys, threading
        from unittest.mock import patch
        from infrastructure.logging import HOPEFXLogger

        manager = HOPEFXLogger()
        entered, release = threading.Event(), threading.Event()
        original = pathlib.Path.mkdir
        def blocked(path, *args, **kwargs):
            entered.set()
            assert release.wait(5)
            return original(path, *args, **kwargs)
        errors = []
        def first():
            try:
                manager.setup(log_dir=sys.argv[1], enable_console=False)
            except Exception as exc:
                errors.append(exc)
        with patch.object(pathlib.Path, 'mkdir', blocked):
            worker = threading.Thread(target=first)
            worker.start()
            try:
                assert entered.wait(5)
                try:
                    manager.setup(log_dir=sys.argv[1], enable_console=False)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError('concurrent setup should be refused')
            finally:
                release.set()
                worker.join(5)
        assert not worker.is_alive() and not errors
        assert manager.shutdown()
        """,
        tmp_path,
    )
