"""
Test Mixins for Johnflix Tests
Provides common functionality and mocks for testing.
"""

from unittest.mock import MagicMock, patch


class RedisCacheMockMixin:
    """
    Mixin to mock Redis cache in tests.

    Usage:
        class MyTestCase(RedisCacheMockMixin, TestCase):
            def test_something(self):
                # Redis cache is automatically mocked
                pass
    """

    @classmethod
    def setUpClass(cls):
        """Mock Redis cache before any tests run"""
        super().setUpClass()

        # Start the patch
        cls.redis_mock_patcher = patch("shared.cache.redis_cache")
        cls.redis_mock = cls.redis_mock_patcher.start()

        # Configure mock behavior
        cls.redis_mock.enabled = False
        cls.redis_mock.get.return_value = None
        cls.redis_mock.set.return_value = True
        cls.redis_mock.get_global.return_value = None
        cls.redis_mock.set_global.return_value = True
        cls.redis_mock.get_user.return_value = None
        cls.redis_mock.set_user.return_value = True
        cls.redis_mock.get_content.return_value = None
        cls.redis_mock.set_content.return_value = True
        cls.redis_mock.delete.return_value = 0
        cls.redis_mock.delete_pattern.return_value = 0
        cls.redis_mock.clear_all.return_value = 0
        cls.redis_mock.exists.return_value = False
        cls.redis_mock.ttl.return_value = -2

    @classmethod
    def tearDownClass(cls):
        """Stop the patch after all tests"""
        cls.redis_mock_patcher.stop()
        super().tearDownClass()


class RedisConnectionMockMixin:
    """
    Mixin to mock Redis connection at a lower level.
    Use this if you need to test Redis connection logic.

    Usage:
        class MyTestCase(RedisConnectionMockMixin, TestCase):
            def test_redis_connection(self):
                # Redis connection is mocked
                pass
    """

    @classmethod
    def setUpClass(cls):
        """Mock Redis client connection before any tests run"""
        super().setUpClass()

        # Start the patch at redis.Redis level
        cls.redis_client_patcher = patch("redis.Redis")
        cls.redis_client_mock = cls.redis_client_patcher.start()

        # Configure mock Redis client
        mock_instance = MagicMock()
        mock_instance.ping.return_value = True
        mock_instance.get.return_value = None
        mock_instance.set.return_value = True
        mock_instance.setex.return_value = True
        mock_instance.delete.return_value = 0
        mock_instance.keys.return_value = []
        mock_instance.exists.return_value = False
        mock_instance.ttl.return_value = -2

        cls.redis_client_mock.return_value = mock_instance

    @classmethod
    def tearDownClass(cls):
        """Stop the patch after all tests"""
        cls.redis_client_patcher.stop()
        super().tearDownClass()


class CacheTestMixin(RedisCacheMockMixin):
    """
    Combined mixin for tests that use caching.
    This is the recommended mixin for most tests.

    Features:
    - Automatically mocks Redis cache
    - Provides helper methods for cache testing

    Usage:
        class MyTestCase(CacheTestMixin, TestCase):
            def test_something(self):
                # Redis is mocked, cache always misses
                response = self.client.get('/api/movies/')
                self.assertEqual(response.status_code, 200)
    """

    def assert_cache_not_used(self):
        """Assert that cache was not called in this test"""
        self.redis_mock.get_global.assert_not_called()
        self.redis_mock.get_user.assert_not_called()
        self.redis_mock.get_content.assert_not_called()

    def assert_cache_miss(self):
        """Assert that cache was checked but returned None (cache miss)"""
        # At least one cache get was called
        cache_called = (
            self.redis_mock.get_global.called
            or self.redis_mock.get_user.called
            or self.redis_mock.get_content.called
        )
        self.assertTrue(cache_called, "Cache should have been checked")

    def reset_cache_mock(self):
        """Reset cache mock call counts between tests"""
        self.redis_mock.reset_mock()
