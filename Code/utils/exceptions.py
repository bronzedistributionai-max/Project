class AppError(Exception):
    """Base class for all custom exceptions in the application.

    Used as a common parent to facilitate catching application-specific errors
    broadly (e.g. in external Thread guards) without catching
    programming errors (such as TypeError or ValueError).
    """
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(self.message)


class UserVisibleValueError(AppError, ValueError):
    """User-facing validation error that must survive RPC transport.

    This bridges a narrow contract gap: some UI paths intentionally catch
    ``ValueError`` for friendly validation/reporting, but the RPC layer only
    forwards subclasses of ``AppError`` unchanged. Inheriting from both keeps
    the local ``except ValueError`` behavior while making the exception safe
    to transport to a client unchanged.
    """

    pass


class DatabaseError(AppError):
    """Error in database operations.

    Raised from: all _db.py files (cases_db, settings_db, status_db, history_db, mapping_db).
    Caught in: UI files — displayed to the user via show_error_dialog().

    Example:
        raise DatabaseError('trademark field cannot be empty')
    """
    pass


class SchedulerError(AppError):
    """Error in the scheduler cycle.

    Raised from: modules/logic.py when a check cycle fails.
    Caught in: modules/scheduler.py to record the failure and affect the Circuit Breaker.

    Example:
        raise SchedulerError('server connection failed during check')
    """
    pass


class OptimisticLockError(DatabaseError):
    """Optimistic concurrency conflict — a row was modified by another caller.

    R-Step 5 / F-10: carries an optional ``post_network_error`` hint that
    the api_client sets to True when the previous attempt failed with a
    network error rather than an HTTP error. The UI uses this to show
    the "the previous save may already have succeeded" message.

    R8-7: ``changed_by`` and ``changed_at`` may be filled in by the
    api_client error enrichment to surface WHO modified the row.
    """

    def __init__(
        self,
        message: str = "Record was modified by another user",
        *,
        post_network_error: bool = False,
        changed_by: str | None = None,
        changed_at: str | None = None,
    ) -> None:
        super().__init__(message)
        self.post_network_error = post_network_error
        self.changed_by = changed_by
        self.changed_at = changed_at


class RecordDeletedError(DatabaseError):
    """A row that was being edited has been deleted by another caller (R8-12).

    Distinct from ``OptimisticLockError`` so the UI can show
    "this record has been deleted" instead of "modified elsewhere".

    Batch 01 / Snake.md 2.16: ``soft_deleted`` distinguishes "the row
    still exists but is tombstoned (Undo/Restore is possible)" from
    "the row is physically gone (no Undo)". The UI can offer a Restore
    action in the first case and a simple dismiss in the second.
    """

    def __init__(
        self,
        message: str = "Record has been deleted",
        *,
        soft_deleted: bool = False,
    ) -> None:
        super().__init__(message)
        self.soft_deleted = soft_deleted


class RPCError(AppError):
    """Generic RPC transport error surfaced by api_client when the server
    raises an exception class the client does not recognise.
    """

    def __init__(self, message: str, *, remote_class: str | None = None) -> None:
        super().__init__(message)
        self.remote_class = remote_class


class AuthenticationError(RPCError):
    """Batch 06 / Snake.md 3.11: raised by api_client on HTTP 401/403.

    Distinct subclass so callers can react specifically — change_listener
    STOPS polling on auth failure instead of retrying forever, and the
    UI can surface "token expired" instead of a generic RPCError toast.
    ``isinstance(exc, RPCError)`` still matches so legacy handlers keep
    working unchanged.
    """

    def __init__(
        self,
        message: str = "Authentication failed",
        *,
        remote_class: str | None = None,
    ) -> None:
        super().__init__(message, remote_class=remote_class)


class ImportValidationError(AppError):
    """Error during import data validation (e.g. from an Excel file).

    Raised from: modules/import_validator.py when validation of a single row fails.
    Caught in: import_validator.py itself inside the import loop to add it to the error report
    without stopping the import for other rows.

    Example:
        raise ImportValidationError(5, 'invalid date in deadline field')
    """
    def __init__(self, row: int, reason: str) -> None:
        self.row = row
        self.reason = reason
        # build the message automatically
        message = f"Row {row}: {reason}"
        super().__init__(message)
