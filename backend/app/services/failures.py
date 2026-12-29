"""Every reason a job can fail, with the message shown to users."""

FAILURE_MESSAGES = {
    "invalid_file": "The file is damaged or is not a valid document",
    "password_protected": "The file is password-protected",
    "too_many_pages": "The document has too many pages",
    "invalid_pages": "The selected pages do not exist in this document",
    "output_too_large": "The result is too large",
    "processing_timeout": "Processing took too long",
    "processing_failed": "The file could not be processed",
    "input_missing": "The uploaded file is no longer available",
    "temporary_failure": "A temporary problem prevented processing. Please try again",
    "worker_lost": "Processing was interrupted. Please try again",
    "expired": "The job was not processed before it expired",
    "deleted": "The job was deleted",
}
