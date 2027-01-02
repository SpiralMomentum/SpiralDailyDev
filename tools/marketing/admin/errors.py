"""화면에 그대로 보여도 되는 오류."""


class ApiFail(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
