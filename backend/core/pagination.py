"""
Default DRF pagination for all router-based listings.

Honors the documented ``?page_size=`` query parameter (the stock
``PageNumberPagination`` silently ignores it), capped at 100 like the
function-based listings.
"""

from rest_framework.pagination import PageNumberPagination


class DefaultPagination(PageNumberPagination):
    page_size_query_param = "page_size"
    max_page_size = 100
