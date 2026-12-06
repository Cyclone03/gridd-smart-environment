from .external_data_acquisition_error import ExternalDataAcquisitionError


class HttpRequestError(ExternalDataAcquisitionError):
    def __init__(self, message, *, status_code=None):
        super().__init__(message)
        self.status_code = status_code
