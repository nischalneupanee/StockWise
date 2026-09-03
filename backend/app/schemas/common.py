from pydantic import BaseModel


class PaginatedResponse[T](BaseModel):
    """Standard paginated response envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class MessageResponse(BaseModel):
    """Standard simple message response."""

    message: str
