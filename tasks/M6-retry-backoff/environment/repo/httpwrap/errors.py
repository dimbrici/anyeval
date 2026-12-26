class HTTPStatusError(Exception):
    def __init__(self, response):
        super().__init__(f"HTTP {response.status}")
        self.response = response
