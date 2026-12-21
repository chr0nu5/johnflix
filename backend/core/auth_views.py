from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView


class DocumentedTokenObtainPairView(TokenObtainPairView):
    """
    Login endpoint to obtain JWT access and refresh tokens.

    Use this endpoint to authenticate a user and receive tokens for API access.
    The access token should be included in the Authorization header for all
    protected endpoints.
    """

    @extend_schema(
        tags=["Authentication"],
        summary="Login - Obtain JWT tokens",
        description="""
        Authenticate with username and password to receive JWT tokens.

        **How to use:**
        1. Send a POST request with your username and password
        2. Receive an access token (valid for 30 days) and refresh token (valid for 365 days)
        3. Include the access token in the Authorization header for subsequent requests:
           `Authorization: Bearer <your_access_token>`

        **Token Lifetime:**
        - Access Token: 30 days
        - Refresh Token: 365 days

        **Security:**
        - Superusers can access hidden content by adding `?hidden=true` to endpoints
        - Regular users can only access public content (hidden=false)
        """,
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "username": {"type": "string", "example": "admin"},
                    "password": {"type": "string", "example": "admin123"},
                },
                "required": ["username", "password"],
            }
        },
        examples=[
            OpenApiExample(
                name="Login Example",
                value={"username": "admin", "password": "<password>"},
                request_only=True,
            ),
            OpenApiExample(
                name="Success Response",
                value={
                    "refresh": "<jwt>",
                    "access": "<jwt>",
                },
                response_only=True,
                status_codes=["200"],
            ),
        ],
        responses={
            status.HTTP_200_OK: OpenApiResponse(
                description="Login successful. Returns access and refresh tokens.",
                response={
                    "type": "object",
                    "properties": {
                        "refresh": {
                            "type": "string",
                            "description": "Refresh token (valid for 365 days)",
                        },
                        "access": {
                            "type": "string",
                            "description": "Access token (valid for 30 days)",
                        },
                    },
                },
            ),
            status.HTTP_401_UNAUTHORIZED: OpenApiResponse(
                description="Invalid credentials",
                response={
                    "type": "object",
                    "properties": {
                        "detail": {
                            "type": "string",
                            "example": "No active account found with the given credentials",
                        }
                    },
                },
            ),
        },
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class DocumentedTokenRefreshView(TokenRefreshView):
    """
    Refresh JWT access token using a valid refresh token.

    Use this endpoint when your access token expires to obtain a new one
    without requiring the user to login again.
    """

    @extend_schema(
        tags=["Authentication"],
        summary="Refresh - Get new access token",
        description="""
        Obtain a new access token using a valid refresh token.

        **How to use:**
        1. When your access token expires, send a POST request with your refresh token
        2. Receive a new access token (and optionally a new refresh token)
        3. Use the new access token for subsequent API requests

        **Token Rotation:**
        - When you refresh, the old refresh token is blacklisted
        - A new refresh token is provided for continued access

        **When to refresh:**
        - Access tokens expire after 30 days
        - The API will return 401 Unauthorized when the token expires
        - Refresh proactively or handle 401 responses by refreshing
        """,
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "refresh": {
                        "type": "string",
                        "example": "<jwt>",
                    }
                },
                "required": ["refresh"],
            }
        },
        examples=[
            OpenApiExample(
                name="Refresh Token Example",
                value={
                    "refresh": "<jwt>"
                },
                request_only=True,
            ),
            OpenApiExample(
                name="Success Response",
                value={
                    "access": "<jwt>",
                    "refresh": "<jwt>",
                },
                response_only=True,
                status_codes=["200"],
            ),
        ],
        responses={
            status.HTTP_200_OK: OpenApiResponse(
                description="Token refresh successful. Returns new access token and optionally a new refresh token.",
                response={
                    "type": "object",
                    "properties": {
                        "access": {
                            "type": "string",
                            "description": "New access token (valid for 30 days)",
                        },
                        "refresh": {
                            "type": "string",
                            "description": "New refresh token (valid for 365 days)",
                        },
                    },
                },
            ),
            status.HTTP_401_UNAUTHORIZED: OpenApiResponse(
                description="Invalid or expired refresh token",
                response={
                    "type": "object",
                    "properties": {
                        "detail": {
                            "type": "string",
                            "example": "Token is invalid or expired",
                        },
                        "code": {"type": "string", "example": "token_not_valid"},
                    },
                },
            ),
        },
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)
