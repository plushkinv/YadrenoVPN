"""Actionable Web operation failures; unknown internal failures belong to the platform."""
from __future__ import annotations

import json
import logging
import re
import uuid

logger = logging.getLogger(__name__)


class WebSourceError(ValueError):
    def __init__(self, code, message, *, file=None, line=None, next_action='Correct the indicated working file and build again.'):
        super().__init__(message)
        self.code, self.file, self.line, self.next_action = code, file, line, next_action


class WebPlatformError(RuntimeError):
    pass


class CompilerEnvironmentError(WebPlatformError):
    """A known compiler prerequisite failure with a safe, administrator-facing cause."""


class CompilerExecutionError(WebPlatformError):
    """A fixed public explanation and a separate, host-measured diagnostic."""

    def __init__(self, message, evidence):
        super().__init__(message)
        self.evidence = evidence


def failure(error, *, operation, root=None, log=True):
    """Return a bounded diagnostic, never a stack trace or a suggestion to repair core."""
    reference = uuid.uuid4().hex[:16]
    if log:
        from bot.services import yadreno_admin_web_diagnostics as diagnostics
        reference = diagnostics.report_recoverable(error) or reference
        if diagnostics.current() is None:
            if isinstance(error, CompilerExecutionError):
                logger.error('Web operation %s failed; diagnostic=%s compiler=%s', operation, reference,
                             json.dumps(error.evidence, separators=(',', ':')))
            else:
                logger.error('Web operation %s failed; diagnostic=%s', operation, reference, exc_info=error)
    if isinstance(error, BlockingIOError):
        error = WebSourceError('web_busy', 'Another source or publication operation is still running.',
                               next_action='Wait for that operation to finish, then retry the same call.')
    source = isinstance(error, WebSourceError)
    known = isinstance(error, (CompilerEnvironmentError, CompilerExecutionError))
    message = str(error) if source or known else 'The Web platform could not complete this operation.'
    if root is not None:
        message = message.replace(str(root), '<installation>')
    normalized = message.replace('\\', '/')
    match = (re.search(r'custom_web/([^\n:(]+)[:(](\d+)(?:[, :](\d+))?', normalized)
             or re.search(r'(src/[^\n:(]+)[:(](\d+)(?:[, :](\d+))?', normalized))
    if source:
        action = error.next_action
    elif isinstance(error, CompilerExecutionError):
        if operation in {'build', 'restore'}:
            action = 'Use diagnostic_id to find the compiler details in the command output.'
        else:
            action = ("Explain the reported build failure in the administrator's language. Include diagnostic_id "
                      "and say that more details are available in the bot logs under that ID.")
    else:
        action = ('Tell the administrator to contact the product developer and provide diagnostic_id. '
                  'Do not inspect or repair platform/compiler sources.')
    return {'status': 'error', 'code': error.code if source else 'web_platform_failure',
            'category': 'source' if source else 'platform', 'operation': operation,
            'error': message[-4000:], 'file': error.file if source and error.file else match[1] if match else None,
            'line': error.line if source and error.line else int(match[2]) if match else None,
            'column': int(match[3]) if match and match[3] else None,
            'next_action': action,
            'diagnostic_id': reference, 'changed': None if operation == 'file.write' and not source else False,
            'publication_changed': False}
