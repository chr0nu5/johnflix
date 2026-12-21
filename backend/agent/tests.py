"""
Agent Tests
Complete test suite for agent app with 100% coverage using mocks.
"""

import json
from unittest.mock import Mock, mock_open, patch

from core.models import Episode, Genre, Media, Movie, Progress, Season, Tag, WatchList
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from agent.models import Conversation, Message, PlayerContext
from agent.tools import (
    advanced_search_tool,
    execute_tool,
    navigate_to_tool,
    recommend_movies_tool,
    search_genres_tool,
    search_movies_tool,
    search_shows_tool,
    search_tags_tool,
)
from agent.views import get_system_prompt, get_user_context

# Agent endpoints require an API key (503 otherwise); use a fake one in tests.
AGENT_TEST_SETTINGS = {"AGENT_API_KEY": "sk-test-key-for-testing-only"}


class ConversationModelTestCase(TestCase):
    """Test suite for Conversation model"""

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass123", first_name="Test"
        )

    def test_create_conversation(self):
        """Test creating a conversation"""
        conversation = Conversation.objects.create(user=self.user)

        self.assertIsNotNone(conversation.hash)
        self.assertEqual(len(conversation.hash), 36)
        self.assertEqual(conversation.user, self.user)
        self.assertIsNone(conversation.title)
        self.assertIsNotNone(conversation.created_date)
        self.assertIsNotNone(conversation.modified_date)

    def test_conversation_auto_hash(self):
        """Test that hash is automatically generated"""
        conversation = Conversation(user=self.user)
        self.assertFalse(conversation.hash)

        conversation.save()
        self.assertTrue(conversation.hash)
        self.assertEqual(len(conversation.hash), 36)

    def test_conversation_custom_hash(self):
        """Test creating conversation with custom hash"""
        custom_hash = "custom-hash-12345"
        conversation = Conversation.objects.create(user=self.user, hash=custom_hash)

        self.assertEqual(conversation.hash, custom_hash)

    def test_conversation_str(self):
        """Test conversation string representation"""
        conversation = Conversation.objects.create(user=self.user)
        expected = f"{self.user.username} - {conversation.hash}"
        self.assertEqual(str(conversation), expected)

        conversation.title = "Test Conversation"
        conversation.save()
        expected = f"{self.user.username} - Test Conversation"
        self.assertEqual(str(conversation), expected)

    def test_conversation_ordering(self):
        """Test that conversations are ordered by created_date desc"""
        conv1 = Conversation.objects.create(user=self.user, title="First")
        conv2 = Conversation.objects.create(user=self.user, title="Second")

        conversations = Conversation.objects.all()
        self.assertEqual(conversations[0], conv2)
        self.assertEqual(conversations[1], conv1)


class MessageModelTestCase(TestCase):
    """Test suite for Message model"""

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.conversation = Conversation.objects.create(user=self.user)

    def test_create_message(self):
        """Test creating a message"""
        message = Message.objects.create(
            conversation=self.conversation, role="user", content="Hello!"
        )

        self.assertEqual(message.conversation, self.conversation)
        self.assertEqual(message.role, "user")
        self.assertEqual(message.content, "Hello!")
        self.assertIsNotNone(message.created_date)

    def test_message_role_choices(self):
        """Test all role choices"""
        roles = ["user", "assistant", "system"]

        for role in roles:
            message = Message.objects.create(
                conversation=self.conversation, role=role, content=f"Test {role}"
            )
            self.assertEqual(message.role, role)

    def test_message_str(self):
        """Test message string representation"""
        content = "This is a test message with more than fifty characters in it"
        message = Message.objects.create(
            conversation=self.conversation, role="user", content=content
        )

        expected = f"user: {content[:50]}..."
        self.assertEqual(str(message), expected)

        # Test short message
        short_content = "Short"
        short_message = Message.objects.create(
            conversation=self.conversation, role="assistant", content=short_content
        )
        expected_short = f"assistant: {short_content}..."
        self.assertEqual(str(short_message), expected_short)

    def test_message_ordering(self):
        """Test that messages are ordered by created_date asc"""
        msg1 = Message.objects.create(
            conversation=self.conversation, role="user", content="First"
        )
        msg2 = Message.objects.create(
            conversation=self.conversation, role="assistant", content="Second"
        )

        messages = Message.objects.all()
        self.assertEqual(messages[0], msg1)
        self.assertEqual(messages[1], msg2)

    def test_message_related_name(self):
        """Test accessing messages through conversation"""
        Message.objects.create(
            conversation=self.conversation, role="user", content="Message 1"
        )
        Message.objects.create(
            conversation=self.conversation, role="assistant", content="Message 2"
        )

        messages = self.conversation.messages.all()
        self.assertEqual(messages.count(), 2)


class HelperFunctionsTestCase(TestCase):
    """Test suite for helper functions"""

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass123", first_name="John"
        )

    @patch("builtins.open", new_callable=mock_open, read_data="Test system prompt")
    def test_get_system_prompt(self, mock_file):
        """Test loading system prompt from file"""
        prompt = get_system_prompt()

        self.assertEqual(prompt, "Test system prompt")
        mock_file.assert_called_once()

    def test_get_user_context_empty(self):
        """Test getting user context with no data"""
        context = get_user_context(self.user)

        self.assertEqual(context["first_name"], "John")
        self.assertEqual(context["watchlist"], [])
        self.assertEqual(context["in_progress"], [])

    def test_get_user_context_with_username_fallback(self):
        """Test user context uses username when first_name is empty"""
        user_no_name = User.objects.create_user(
            username="noname", password="testpass123"
        )
        context = get_user_context(user_no_name)

        self.assertEqual(context["first_name"], "noname")

    def test_get_user_context_with_movie_watchlist(self):
        """Test user context with movies in watchlist"""
        movie1 = Movie.objects.create(title="Movie 1", duration=7200)
        movie2 = Movie.objects.create(title="Movie 2", duration=5400)

        WatchList.objects.create(user=self.user, movie=movie1)
        WatchList.objects.create(user=self.user, movie=movie2)

        context = get_user_context(self.user)

        self.assertEqual(len(context["watchlist"]), 2)
        self.assertIn("Movie 1", context["watchlist"])
        self.assertIn("Movie 2", context["watchlist"])

    def test_get_user_context_with_episode_watchlist(self):
        """Test user context with episodes in watchlist"""
        from core.models import Content

        content = Content.objects.create(name="Test Show")
        media = Media.objects.create(content=content, name="Test Show")
        season = Season.objects.create(media=media, number=1)
        episode = Episode.objects.create(
            season=season, number=1, title="Pilot", duration=2700
        )

        WatchList.objects.create(user=self.user, episode=episode)

        context = get_user_context(self.user)

        self.assertEqual(len(context["watchlist"]), 1)
        self.assertIn("Test Show - S1E1: Pilot", context["watchlist"])

    def test_get_user_context_with_movie_progress(self):
        """Test user context with movie progress"""
        movie = Movie.objects.create(title="Movie 1", duration=7200)
        Progress.objects.create(user=self.user, movie=movie, time=3600)

        context = get_user_context(self.user)

        self.assertEqual(len(context["in_progress"]), 1)
        self.assertEqual(context["in_progress"][0]["title"], "Movie 1")
        self.assertEqual(context["in_progress"][0]["progress"], "50%")

    def test_get_user_context_with_episode_progress(self):
        """Test user context with episode progress"""
        from core.models import Content

        content = Content.objects.create(name="Test Show")
        media = Media.objects.create(content=content, name="Test Show")
        season = Season.objects.create(media=media, number=1)
        episode = Episode.objects.create(
            season=season, number=1, title="Pilot", duration=2700
        )

        Progress.objects.create(user=self.user, episode=episode, time=1350)

        context = get_user_context(self.user)

        self.assertEqual(len(context["in_progress"]), 1)
        self.assertEqual(context["in_progress"][0]["title"], "Test Show - S1E1")
        self.assertEqual(context["in_progress"][0]["progress"], "50%")

    def test_get_user_context_progress_without_duration(self):
        """Test progress handling when duration is None or 0"""
        movie1 = Movie.objects.create(title="Movie 1", duration=0)
        # duration cannot be None (NOT NULL constraint), skip that test

        Progress.objects.create(user=self.user, movie=movie1, time=100)

        context = get_user_context(self.user)

        # Should not include movies with 0 duration
        self.assertEqual(len(context["in_progress"]), 0)

    def test_get_user_context_watchlist_limit(self):
        """Test that watchlist is limited to 20 items"""
        for i in range(25):
            movie = Movie.objects.create(title=f"Movie {i}", duration=7200)
            WatchList.objects.create(user=self.user, movie=movie)

        context = get_user_context(self.user)

        self.assertEqual(len(context["watchlist"]), 20)

    def test_get_user_context_progress_limit(self):
        """Test that progress is limited to 10 items"""
        for i in range(15):
            movie = Movie.objects.create(title=f"Movie {i}", duration=7200)
            Progress.objects.create(user=self.user, movie=movie, time=3600)

        context = get_user_context(self.user)

        self.assertEqual(len(context["in_progress"]), 10)


class ToolFunctionsTestCase(TestCase):
    """Test suite for tool functions"""

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.genre_action = Genre.objects.create(name="Action", hidden=False)
        self.genre_drama = Genre.objects.create(name="Drama", hidden=False)
        self.tag_actor = Tag.objects.create(name="Brad Pitt")

    def test_recommend_movies_tool_with_results(self):
        """Test recommend_movies_tool with matching movies"""
        movie = Movie.objects.create(
            title="Action Movie",
            description="Great action",
            duration=7200,
            hidden=False,
        )

        results = recommend_movies_tool("Action", self.user)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Action Movie")
        self.assertIn("duration", results[0])
        self.assertIn("url", results[0])

    def test_recommend_movies_tool_no_results(self):
        """Test recommend_movies_tool when no movies match"""
        results = recommend_movies_tool("Nonexistent", self.user)

        # Should return empty list or recommendation engine results
        self.assertIsInstance(results, list)

    def test_search_genres_tool_all(self):
        """Test search_genres_tool without query"""
        results = search_genres_tool("")

        self.assertEqual(len(results), 2)
        # Check both genres are present (order may vary)
        genre_names = [r["name"] for r in results]
        self.assertIn("Action", genre_names)
        self.assertIn("Drama", genre_names)

    def test_search_genres_tool_with_query(self):
        """Test search_genres_tool with query"""
        results = search_genres_tool("Act")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Action")

    def test_search_genres_tool_hidden(self):
        """Test that hidden genres are excluded"""
        Genre.objects.create(name="Hidden Genre", hidden=True)

        results = search_genres_tool("")

        genre_names = [r["name"] for r in results]
        self.assertNotIn("Hidden Genre", genre_names)

    def test_search_movies_tool_with_results(self):
        """Test search_movies_tool with matching movies"""
        movie = Movie.objects.create(
            title="Test Movie", description="Description", duration=7200, hidden=False
        )
        movie.genre.add(self.genre_action)

        results = search_movies_tool("Test", self.user)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Test Movie")
        self.assertIn("Action", results[0]["genres"])

    def test_search_movies_tool_no_results(self):
        """Test search_movies_tool with no matches"""
        results = search_movies_tool("Nonexistent", self.user)

        self.assertIsInstance(results, list)

    def test_search_tags_tool_all(self):
        """Test search_tags_tool without query"""
        results = search_tags_tool("")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Brad Pitt")

    def test_search_tags_tool_with_query(self):
        """Test search_tags_tool with query"""
        Tag.objects.create(name="Tom Hanks")

        results = search_tags_tool("Brad")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Brad Pitt")

    def test_search_shows_tool(self):
        """Test search_shows_tool"""
        from core.models import Content

        content = Content.objects.create(name="Test Show")
        media = Media.objects.create(
            content=content, name="Test Show", description="Great show", hidden=False
        )
        media.genre.add(self.genre_action)

        results = search_shows_tool("Test")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Test Show")
        self.assertIn("Action", results[0]["genres"])

    def test_advanced_search_tool_by_query(self):
        """Test advanced_search_tool with text query"""
        Movie.objects.create(
            title="Inception", description="Dream heist", duration=7200, hidden=False
        )

        results = advanced_search_tool(query="Inception")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Inception")

    def test_advanced_search_tool_by_genre(self):
        """Test advanced_search_tool filtering by genre"""
        movie = Movie.objects.create(title="Action Movie", duration=7200, hidden=False)
        movie.genre.add(self.genre_action)

        Movie.objects.create(
            title="Drama Movie", duration=5400, hidden=False
        ).genre.add(self.genre_drama)

        results = advanced_search_tool(genres="Action")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Action Movie")

    def test_advanced_search_tool_by_tags(self):
        """Test advanced_search_tool filtering by tags"""
        movie = Movie.objects.create(title="Brad Movie", duration=7200, hidden=False)
        movie.tag.add(self.tag_actor)

        results = advanced_search_tool(tags="Brad Pitt")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Brad Movie")

    def test_advanced_search_tool_combined_filters(self):
        """Test advanced_search_tool with multiple filters"""
        movie = Movie.objects.create(
            title="Action Movie",
            description="Brad Pitt action",
            duration=7200,
            hidden=False,
        )
        movie.genre.add(self.genre_action)
        movie.tag.add(self.tag_actor)

        results = advanced_search_tool(
            query="action", genres="Action", tags="Brad Pitt"
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Action Movie")

    def test_advanced_search_tool_ordering(self):
        """Test advanced_search_tool with different ordering"""
        Movie.objects.create(title="Z Movie", duration=7200, hidden=False)
        Movie.objects.create(title="A Movie", duration=5400, hidden=False)

        results = advanced_search_tool(ordering="title")
        self.assertEqual(results[0]["title"], "A Movie")

        results = advanced_search_tool(ordering="-title")
        self.assertEqual(results[0]["title"], "Z Movie")

    def test_advanced_search_tool_invalid_ordering(self):
        """Test advanced_search_tool with invalid ordering falls back to default"""
        Movie.objects.create(title="Movie 1", duration=7200, hidden=False)

        results = advanced_search_tool(ordering="invalid_field")

        # Should still return results with default ordering
        self.assertEqual(len(results), 1)

    def test_navigate_to_tool_player(self):
        """Test navigate_to_tool with player path"""
        result = navigate_to_tool("/player/abc123")

        self.assertEqual(result["path"], "/player/abc123")

    def test_navigate_to_tool_genre(self):
        """Test navigate_to_tool with genre path"""
        result = navigate_to_tool("/genre/def456")

        self.assertEqual(result["path"], "/genre/def456")

    def test_navigate_to_tool_valid_destination(self):
        """Test navigate_to_tool with valid destination"""
        result = navigate_to_tool("movies")

        self.assertEqual(result["path"], "/movies")

    def test_navigate_to_tool_invalid_destination(self):
        """Test navigate_to_tool with invalid destination defaults to home"""
        result = navigate_to_tool("invalid_page")

        self.assertEqual(result["path"], "/home")

    def test_execute_tool_advanced_search(self):
        """Test execute_tool with advanced_search"""
        Movie.objects.create(title="Test", duration=7200, hidden=False)

        result = execute_tool("advanced_search", {"query": "Test"}, self.user)

        self.assertIsInstance(result, list)

    def test_execute_tool_search_genres(self):
        """Test execute_tool with search_genres"""
        result = execute_tool("search_genres", {"query": "Action"}, self.user)

        self.assertIsInstance(result, list)

    def test_execute_tool_search_tags(self):
        """Test execute_tool with search_tags"""
        result = execute_tool("search_tags", {"query": "Brad"}, self.user)

        self.assertIsInstance(result, list)

    def test_execute_tool_search_shows(self):
        """Test execute_tool with search_shows"""
        result = execute_tool("search_shows", {"query": "Test"}, self.user)

        self.assertIsInstance(result, list)

    def test_execute_tool_navigate_to(self):
        """Test execute_tool with navigate_to"""
        result = execute_tool("navigate_to", {"destination": "movies"}, self.user)

        self.assertIsNotNone(result)
        self.assertEqual(result["path"], "/movies")

    def test_execute_tool_backward_compatibility(self):
        """Test execute_tool with old tool names"""
        Movie.objects.create(title="Test", duration=7200, hidden=False)

        result = execute_tool("search_movies", {"query": "Test"}, self.user)
        self.assertIsInstance(result, list)

        result = execute_tool("recommend_movies", {"query": "Test"}, self.user)
        self.assertIsInstance(result, list)

    def test_execute_tool_unknown(self):
        """Test execute_tool with unknown tool name"""
        result = execute_tool("unknown_tool", {}, self.user)

        self.assertIsNone(result)


@override_settings(**AGENT_TEST_SETTINGS)
class ChatEndpointTestCase(TestCase):
    """Test suite for chat endpoint"""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="testuser", password="testpass123", first_name="John"
        )
        self.chat_url = reverse("agent_chat")

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_success(self, mock_prompt, mock_client):
        """Test successful chat interaction"""
        mock_prompt.return_value = "System prompt"

        # Setup mock OpenAI client
        mock_openai_instance = Mock()
        mock_client.return_value = mock_openai_instance
        # Mock OpenAI response
        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message = Mock()
        mock_response.choices[0].message.content = "Hello! How can I help you?"
        mock_response.choices[0].message.tool_calls = None
        mock_client.return_value.chat.completions.create.return_value = mock_response

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url, {"message": "Hi there!"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("conversation_id", response.data)
        self.assertIn("message", response.data)
        self.assertEqual(response.data["message"], "Hello! How can I help you?")

    def test_chat_unauthenticated(self):
        """Test chat endpoint requires authentication"""
        response = self.client.post(self.chat_url, {"message": "Hi"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_chat_empty_message(self):
        """Test chat with empty message"""
        self.client.force_authenticate(user=self.user)
        response = self.client.post(self.chat_url, {"message": ""}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    def test_chat_missing_message(self):
        """Test chat without message field"""
        self.client.force_authenticate(user=self.user)
        response = self.client.post(self.chat_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_with_existing_conversation(self, mock_prompt, mock_client):
        """Test chat with existing conversation ID"""
        mock_prompt.return_value = "System prompt"

        # Setup mock OpenAI client
        mock_openai_instance = Mock()
        mock_client.return_value = mock_openai_instance
        conversation = Conversation.objects.create(user=self.user, title="Test Conv")

        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message = Mock()
        mock_response.choices[0].message.content = "Response"
        mock_response.choices[0].message.tool_calls = None
        mock_client.return_value.chat.completions.create.return_value = mock_response

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url,
            {"message": "Hello", "conversation_id": conversation.hash},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["conversation_id"], conversation.hash)

    def test_chat_with_invalid_conversation_id(self):
        """Test chat with non-existent conversation ID"""
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url,
            {"message": "Hello", "conversation_id": "invalid-id"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_with_tool_calls(self, mock_prompt, mock_client):
        """Test chat with tool calls without forced auto-navigation"""
        mock_prompt.return_value = "System prompt"

        # Setup mock OpenAI client
        mock_openai_instance = Mock()
        mock_client.return_value = mock_openai_instance
        # Mock first response with tool call
        mock_tool_call = Mock()
        mock_tool_call.id = "call_123"
        mock_tool_call.function.name = "advanced_search"
        mock_tool_call.function.arguments = '{"query": "action"}'

        mock_response1 = Mock()
        mock_response1.choices = [Mock()]
        mock_response1.choices[0].message = Mock()
        mock_response1.choices[0].message.content = None
        mock_response1.choices[0].message.tool_calls = [mock_tool_call]

        # Mock second response with final answer
        mock_response2 = Mock()
        mock_response2.choices = [Mock()]
        mock_response2.choices[0].message = Mock()
        mock_response2.choices[0].message.content = "Here are action movies!"
        mock_response2.choices[0].message.tool_calls = None

        mock_client.return_value.chat.completions.create.side_effect = [
            mock_response1,
            mock_response2,
        ]

        # Create a movie for the tool to find
        movie = Movie.objects.create(title="Action Movie", duration=7200, hidden=False)

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url, {"message": "Show me action movies"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("navigate_to", response.data)

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_with_navigate_tool(self, mock_prompt, mock_client):
        """Test chat with navigate_to tool"""
        mock_prompt.return_value = "System prompt"

        # Setup mock OpenAI client
        mock_openai_instance = Mock()
        mock_client.return_value = mock_openai_instance
        mock_tool_call = Mock()
        mock_tool_call.id = "call_456"
        mock_tool_call.function.name = "navigate_to"
        mock_tool_call.function.arguments = '{"destination": "/player/abc123"}'

        mock_response1 = Mock()
        mock_response1.choices = [Mock()]
        mock_response1.choices[0].message = Mock()
        mock_response1.choices[0].message.content = None
        mock_response1.choices[0].message.tool_calls = [mock_tool_call]

        mock_response2 = Mock()
        mock_response2.choices = [Mock()]
        mock_response2.choices[0].message = Mock()
        mock_response2.choices[0].message.content = "Opening the movie!"

        mock_client.return_value.chat.completions.create.side_effect = [
            mock_response1,
            mock_response2,
        ]

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url, {"message": "Play Inception"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["navigate_to"], "/player/abc123")

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_api_error(self, mock_prompt, mock_client):
        """Test chat when OpenAI API fails"""
        mock_prompt.return_value = "System prompt"

        # Setup mock OpenAI client
        mock_openai_instance = Mock()
        mock_client.return_value = mock_openai_instance
        mock_client.return_value.chat.completions.create.side_effect = Exception("API Error")

        self.client.force_authenticate(user=self.user)
        response = self.client.post(self.chat_url, {"message": "Hi"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertIn("error", response.data)

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_creates_conversation_title(self, mock_prompt, mock_client):
        """Test that first chat creates conversation title"""
        mock_prompt.return_value = "System prompt"

        # Setup mock OpenAI client
        mock_openai_instance = Mock()
        mock_client.return_value = mock_openai_instance
        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message = Mock()
        mock_response.choices[0].message.content = "Response"
        mock_response.choices[0].message.tool_calls = None
        mock_client.return_value.chat.completions.create.return_value = mock_response

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url, {"message": "This is a test message"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        conversation = Conversation.objects.get(hash=response.data["conversation_id"])
        self.assertIsNotNone(conversation.title)
        self.assertTrue(conversation.title.startswith("This is a test message"))

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_with_current_page_context(self, mock_prompt, mock_client):
        """Test chat includes current page in context"""
        mock_prompt.return_value = "System prompt"

        # Setup mock OpenAI client
        mock_openai_instance = Mock()
        mock_client.return_value = mock_openai_instance
        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message = Mock()
        mock_response.choices[0].message.content = "Response"
        mock_response.choices[0].message.tool_calls = None
        mock_client.return_value.chat.completions.create.return_value = mock_response

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url,
            {"message": "Hello", "current_page": "/player/movie123"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Check that system message included current page
        call_args = mock_client.return_value.chat.completions.create.call_args
        messages = call_args.kwargs["messages"]
        system_message = messages[0]["content"]
        self.assertIn("Currently watching", system_message)


@override_settings(**AGENT_TEST_SETTINGS)
class ConversationHistoryEndpointTestCase(TestCase):
    """Test suite for conversation history endpoint"""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.history_url = reverse("agent_history")

    def test_list_conversations_unauthenticated(self):
        """Test that listing conversations requires authentication"""
        response = self.client.get(self.history_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_conversations_empty(self):
        """Test listing conversations when user has none"""
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.history_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["conversations"]), 0)

    def test_list_conversations(self):
        """Test listing user's conversations"""
        conv1 = Conversation.objects.create(user=self.user, title="Conv 1")
        conv2 = Conversation.objects.create(user=self.user, title="Conv 2")

        Message.objects.create(conversation=conv1, role="user", content="Hello")
        Message.objects.create(conversation=conv1, role="assistant", content="Hi")

        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.history_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["conversations"]), 2)
        self.assertEqual(response.data["conversations"][0]["title"], "Conv 2")

    def test_get_specific_conversation(self):
        """Test getting specific conversation details"""
        conversation = Conversation.objects.create(user=self.user, title="Test")

        Message.objects.create(conversation=conversation, role="user", content="Hi")
        Message.objects.create(
            conversation=conversation, role="assistant", content="Hello"
        )
        Message.objects.create(
            conversation=conversation, role="system", content="System"
        )

        self.client.force_authenticate(user=self.user)
        url = reverse(
            "agent_history_detail", kwargs={"conversation_id": conversation.hash}
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["conversation_id"], conversation.hash)
        self.assertEqual(len(response.data["messages"]), 2)  # System message excluded

    def test_get_nonexistent_conversation(self):
        """Test getting conversation that doesn't exist"""
        self.client.force_authenticate(user=self.user)
        url = reverse("agent_history_detail", kwargs={"conversation_id": "invalid-id"})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_get_other_users_conversation(self):
        """Test that users can't access other users' conversations"""
        other_user = User.objects.create_user(
            username="otheruser", password="testpass123"
        )
        other_conversation = Conversation.objects.create(user=other_user, title="Other")

        self.client.force_authenticate(user=self.user)
        url = reverse(
            "agent_history_detail", kwargs={"conversation_id": other_conversation.hash}
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_chat_with_watchlist_context(self):
        """Test chat includes watchlist in system message"""
        # Create 7 watchlist items to test truncation
        for i in range(7):
            movie = Movie.objects.create(title=f"Movie {i}", duration=120)
            WatchList.objects.create(user=self.user, movie=movie)

        self.client.force_authenticate(user=self.user)

        with patch("agent.views.get_agent_client") as mock_client:
            mock_message = Mock()
            mock_message.content = "Here are your watchlist items"
            mock_message.tool_calls = None

            mock_choice = Mock()
            mock_choice.message = mock_message

            mock_response = Mock()
            mock_response.choices = [mock_choice]

            mock_client.return_value.chat.completions.create.return_value = mock_response

            response = self.client.post(
                reverse("agent_chat"), {"message": "show my watchlist"}, format="json"
            )

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            # Verify system message includes watchlist
            call_args = mock_client.return_value.chat.completions.create.call_args
            messages = call_args.kwargs["messages"]
            system_msg = next(m["content"] for m in messages if m["role"] == "system")
            self.assertIn("Watchlist", system_msg)
            self.assertIn("7 items", system_msg)

    def test_chat_with_progress_context(self):
        """Test chat includes in_progress in system message"""
        # Create 4 movies with progress
        for i in range(4):
            movie = Movie.objects.create(title=f"Movie {i}", duration=120)
            Progress.objects.create(user=self.user, movie=movie, time=60)

        self.client.force_authenticate(user=self.user)

        with patch("agent.views.get_agent_client") as mock_client:
            mock_message = Mock()
            mock_message.content = "Continue watching"
            mock_message.tool_calls = None

            mock_choice = Mock()
            mock_choice.message = mock_message

            mock_response = Mock()
            mock_response.choices = [mock_choice]

            mock_client.return_value.chat.completions.create.return_value = mock_response

            response = self.client.post(
                reverse("agent_chat"), {"message": "what am I watching?"}, format="json"
            )

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            # Verify system message includes progress
            call_args = mock_client.return_value.chat.completions.create.call_args
            messages = call_args.kwargs["messages"]
            system_msg = next(m["content"] for m in messages if m["role"] == "system")
            self.assertIn("Currently watching:", system_msg)
            # Should show at least one of the movies (system shows first 3)
            self.assertTrue(
                "Movie 0" in system_msg
                or "Movie 1" in system_msg
                or "Movie 2" in system_msg
            )

    def test_chat_with_player_current_page(self):
        """Test chat with current_page in player"""
        self.client.force_authenticate(user=self.user)

        with patch("agent.views.get_agent_client") as mock_client:
            mock_message = Mock()
            mock_message.content = "AI subtitles available"
            mock_message.tool_calls = None

            mock_choice = Mock()
            mock_choice.message = mock_message

            mock_response = Mock()
            mock_response.choices = [mock_choice]

            mock_client.return_value.chat.completions.create.return_value = mock_response

            response = self.client.post(
                reverse("agent_chat"),
                {"message": "help", "current_page": "/player/abc123"},
                format="json",
            )

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            # Verify system message mentions player
            call_args = mock_client.return_value.chat.completions.create.call_args
            messages = call_args.kwargs["messages"]
            system_msg = next(m["content"] for m in messages if m["role"] == "system")
            self.assertIn("Currently watching:", system_msg)
            self.assertIn("player context", system_msg)

    def test_chat_with_non_player_current_page(self):
        """Test chat with current_page not in player"""
        self.client.force_authenticate(user=self.user)

        with patch("agent.views.get_agent_client") as mock_client:
            mock_message = Mock()
            mock_message.content = "Browse movies here"
            mock_message.tool_calls = None

            mock_choice = Mock()
            mock_choice.message = mock_message

            mock_response = Mock()
            mock_response.choices = [mock_choice]

            mock_client.return_value.chat.completions.create.return_value = mock_response

            response = self.client.post(
                reverse("agent_chat"),
                {"message": "help", "current_page": "/movies"},
                format="json",
            )

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            # Verify system message includes current page
            call_args = mock_client.return_value.chat.completions.create.call_args
            messages = call_args.kwargs["messages"]
            system_msg = next(m["content"] for m in messages if m["role"] == "system")
            self.assertIn("Current page: /movies", system_msg)

    def test_chat_with_navigate_string_result(self):
        """Test chat with navigate_to tool returning string path"""
        self.client.force_authenticate(user=self.user)

        with patch("agent.views.get_agent_client") as mock_client:
            # First call - tool call
            mock_tool_call = Mock()
            mock_tool_call.id = "call_123"
            mock_tool_call.function.name = "navigate_to"
            mock_tool_call.function.arguments = '{"destination": "/movies"}'

            mock_message1 = Mock()
            mock_message1.content = None
            mock_message1.tool_calls = [mock_tool_call]

            mock_choice1 = Mock()
            mock_choice1.message = mock_message1

            mock_response1 = Mock()
            mock_response1.choices = [mock_choice1]

            # Second call - final response
            mock_message2 = Mock()
            mock_message2.content = "Navigating to movies"
            mock_message2.tool_calls = None

            mock_choice2 = Mock()
            mock_choice2.message = mock_message2

            mock_response2 = Mock()
            mock_response2.choices = [mock_choice2]

            mock_client.return_value.chat.completions.create.side_effect = [
                mock_response1,
                mock_response2,
            ]

            # Mock navigate_to to return string
            with patch("agent.tools.navigate_to_tool") as mock_navigate:
                mock_navigate.return_value = "/movies"  # Return string directly

                response = self.client.post(
                    reverse("agent_chat"), {"message": "go to movies"}, format="json"
                )

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertIn("navigate_to", response.data)
                self.assertEqual(response.data["navigate_to"], "/movies")

    def test_chat_conversation_history_limit(self):
        """Test that chat includes last 10 messages from history"""
        conversation = Conversation.objects.create(user=self.user, title="Test")

        # Create 15 messages to test limit
        for i in range(15):
            Message.objects.create(
                conversation=conversation,
                role="user" if i % 2 == 0 else "assistant",
                content=f"Message {i}",
            )

        self.client.force_authenticate(user=self.user)

        with patch("agent.views.get_agent_client") as mock_client:
            mock_message = Mock()
            mock_message.content = "Got it"
            mock_message.tool_calls = None

            mock_choice = Mock()
            mock_choice.message = mock_message

            mock_response = Mock()
            mock_response.choices = [mock_choice]

            mock_client.return_value.chat.completions.create.return_value = mock_response

            response = self.client.post(
                reverse("agent_chat"),
                {"message": "new message", "conversation_id": conversation.hash},
                format="json",
            )

            self.assertEqual(response.status_code, status.HTTP_200_OK)

            # Verify only last 10 messages + system + new message are sent
            call_args = mock_client.return_value.chat.completions.create.call_args
            messages = call_args.kwargs["messages"]
            # Should have: 1 system + 10 history + 1 new = 12 total
            self.assertEqual(len(messages), 12)


@override_settings(**AGENT_TEST_SETTINGS)
class PlayerContextHeartbeatTestCase(TestCase):
    """Tests for player context heartbeat endpoint and chat context fallback."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="contextuser", password="testpass123"
        )
        self.heartbeat_url = reverse("agent_player_context_heartbeat")
        self.chat_url = reverse("agent_chat")

    def test_heartbeat_requires_authentication(self):
        response = self.client.post(self.heartbeat_url, {"current_page": "/player/x"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_heartbeat_creates_or_updates_context(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.heartbeat_url,
            {
                "session_id": "session-1",
                "current_page": "/player/hash123",
                "current_media_hash": "hash123",
                "media_type": "movie",
                "is_playing": True,
                "current_time": 120,
                "duration": 600,
                "playback_rate": 1,
                "volume": 0.8,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(PlayerContext.objects.count(), 1)
        ctx = PlayerContext.objects.get(user=self.user)
        self.assertEqual(ctx.current_page, "/player/hash123")
        self.assertEqual(ctx.current_media_hash, "hash123")
        self.assertAlmostEqual(ctx.progress_pct, 20.0)

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_chat_uses_heartbeat_context_when_media_not_passed(
        self, mock_prompt, mock_client
    ):
        mock_prompt.return_value = "System prompt"
        movie = Movie.objects.create(title="Context Movie", duration=7200, hidden=False)

        PlayerContext.objects.create(
            user=self.user,
            current_page=f"/player/{movie.hash}",
            current_media_hash=movie.hash,
            media_type="movie",
            is_playing=True,
            current_time=300,
            duration=7200,
            progress_pct=4.16,
        )

        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message = Mock()
        mock_response.choices[0].message.content = "Using your player context."
        mock_response.choices[0].message.tool_calls = None
        mock_client.return_value.chat.completions.create.return_value = mock_response

        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.chat_url,
            {"message": "what am I watching right now?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        call_args = mock_client.return_value.chat.completions.create.call_args
        messages = call_args.kwargs["messages"]
        system_msg = next(m["content"] for m in messages if m["role"] == "system")
        self.assertIn("Latest Player State", system_msg)
        self.assertIn("Currently Playing Movie", system_msg)
        self.assertIn("Context Movie", system_msg)


class AdminTestCase(TestCase):
    """Test cases for admin.py methods"""

    def setUp(self):
        """Set up test data"""
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.conversation = Conversation.objects.create(
            user=self.user, title="Test Conversation"
        )
        Message.objects.create(
            conversation=self.conversation,
            role="user",
            content="Hello, this is a test message that is quite long to test the preview truncation feature in the admin panel.",
        )

    def test_conversation_message_count(self):
        """Test ConversationAdmin.message_count method"""
        from agent.admin import ConversationAdmin

        admin_instance = ConversationAdmin(Conversation, None)
        count = admin_instance.message_count(self.conversation)

        self.assertEqual(count, 1)

    def test_message_content_preview(self):
        """Test MessageAdmin.content_preview method"""
        from agent.admin import MessageAdmin

        admin_instance = MessageAdmin(Message, None)
        message = self.conversation.messages.first()
        preview = admin_instance.content_preview(message)

        # Should be truncated to 100 chars + "..."
        self.assertEqual(len(preview), 103)
        self.assertTrue(preview.endswith("..."))

    def test_message_content_preview_short(self):
        """Test MessageAdmin.content_preview with short content"""
        from agent.admin import MessageAdmin

        short_message = Message.objects.create(
            conversation=self.conversation, role="assistant", content="Short"
        )

        admin_instance = MessageAdmin(Message, None)
        preview = admin_instance.content_preview(short_message)

        # Should not be truncated
        self.assertEqual(preview, "Short")
        self.assertFalse(preview.endswith("..."))

    def test_message_inline_has_add_permission(self):
        """Test MessageInline.has_add_permission returns False"""
        from django.contrib.admin.sites import AdminSite

        from agent.admin import MessageInline

        site = AdminSite()
        inline_instance = MessageInline(Conversation, site)
        has_permission = inline_instance.has_add_permission(None, None)

        # Should not allow adding messages through inline
        self.assertFalse(has_permission)


def _make_stream_chunk(text):
    """Build a mock streaming chunk (choices[0].delta.content)."""
    delta = Mock()
    delta.content = text
    choice = Mock()
    choice.delta = delta
    chunk = Mock()
    chunk.choices = [choice]
    return chunk


def _parse_sse_events(raw):
    """Parse 'event: <type>\\ndata: <json>\\n\\n' blocks into (type, payload) tuples."""
    events = []
    for block in raw.strip().split("\n\n"):
        event_type = None
        data = None
        for line in block.split("\n"):
            if line.startswith("event: "):
                event_type = line[len("event: "):]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: "):])
        events.append((event_type, data))
    return events


class AgentDisabledTestCase(TestCase):
    """Without AGENT_API_KEY the chat endpoints must answer 503."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="nokeyuser", password="testpass123"
        )
        self.client.force_authenticate(user=self.user)

    @override_settings(AGENT_API_KEY="")
    def test_chat_returns_503_without_key(self):
        response = self.client.post(
            reverse("agent_chat"), {"message": "Hi"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data, {"error": "Agent is not configured"})
        # Nothing may be persisted when the agent is disabled.
        self.assertEqual(Conversation.objects.count(), 0)
        self.assertEqual(Message.objects.count(), 0)

    @override_settings(AGENT_API_KEY="")
    def test_chat_stream_returns_503_without_key(self):
        response = self.client.post(
            reverse("agent_chat_stream"), {"message": "Hi"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data, {"error": "Agent is not configured"})


@override_settings(**AGENT_TEST_SETTINGS)
class ChatStreamEndpointTestCase(TestCase):
    """Test suite for the SSE chat stream endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="streamuser", password="testpass123", first_name="Stream"
        )
        self.stream_url = reverse("agent_chat_stream")
        self.client.force_authenticate(user=self.user)

    def _post_stream(self, payload):
        response = self.client.post(self.stream_url, payload, format="json")
        if response.status_code != status.HTTP_200_OK:
            return response, None
        raw = b"".join(response.streaming_content).decode("utf-8")
        return response, _parse_sse_events(raw)

    def test_stream_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(self.stream_url, {"message": "Hi"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_stream_requires_message(self):
        response = self.client.post(self.stream_url, {"message": ""}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data, {"error": "Message is required"})

    def test_stream_invalid_conversation_returns_404(self):
        response = self.client.post(
            self.stream_url,
            {"message": "Hi", "conversation_id": "invalid-id"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.data, {"error": "Conversation not found"})

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_stream_without_tool_calls(self, mock_prompt, mock_client):
        """Plain answer: token event(s) then done with persisted message."""
        mock_prompt.return_value = "System prompt"

        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message = Mock()
        mock_response.choices[0].message.content = "Hello! How can I help?"
        mock_response.choices[0].message.tool_calls = None
        mock_client.return_value.chat.completions.create.return_value = mock_response

        response, events = self._post_stream({"message": "Hi there!"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "text/event-stream")

        event_types = [etype for etype, _ in events]
        self.assertEqual(event_types, ["token", "done"])
        self.assertEqual(events[0][1], {"text": "Hello! How can I help?"})

        done_payload = events[-1][1]
        self.assertEqual(done_payload["message"], "Hello! How can I help?")
        self.assertNotIn("navigate_to", done_payload)

        conversation = Conversation.objects.get(hash=done_payload["conversation_id"])
        roles = list(conversation.messages.values_list("role", flat=True))
        self.assertEqual(roles, ["user", "assistant"])
        self.assertEqual(
            conversation.messages.last().content, "Hello! How can I help?"
        )
        # Title set on first exchange, same rule as legacy chat.
        self.assertTrue(conversation.title.startswith("Hi there!"))

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_stream_with_tool_calls_event_order(self, mock_prompt, mock_client):
        """tool_call -> navigate -> token deltas -> done (with navigate_to)."""
        mock_prompt.return_value = "System prompt"
        movie = Movie.objects.create(title="Inception", duration=8880, hidden=False)

        mock_tool_call = Mock()
        mock_tool_call.id = "call_123"
        mock_tool_call.function.name = "advanced_search"
        mock_tool_call.function.arguments = '{"query": "Inception"}'

        mock_response1 = Mock()
        mock_response1.choices = [Mock()]
        mock_response1.choices[0].message = Mock()
        mock_response1.choices[0].message.content = None
        mock_response1.choices[0].message.tool_calls = [mock_tool_call]

        stream_chunks = [
            _make_stream_chunk("Starting "),
            _make_stream_chunk("Inception!"),
        ]
        mock_client.return_value.chat.completions.create.side_effect = [
            mock_response1,
            stream_chunks,
        ]

        response, events = self._post_stream({"message": "play Inception"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        event_types = [etype for etype, _ in events]
        self.assertEqual(
            event_types, ["tool_call", "navigate", "token", "token", "done"]
        )
        self.assertEqual(events[0][1], {"name": "advanced_search"})
        self.assertEqual(events[1][1], {"path": f"/player/{movie.hash}"})
        self.assertEqual(events[2][1], {"text": "Starting "})
        self.assertEqual(events[3][1], {"text": "Inception!"})

        done_payload = events[-1][1]
        self.assertEqual(done_payload["message"], "Starting Inception!")
        self.assertEqual(done_payload["navigate_to"], f"/player/{movie.hash}")
        self.assertIn("conversation_id", done_payload)

        # Second LLM round must be streamed.
        final_call = mock_client.return_value.chat.completions.create.call_args_list[1]
        self.assertTrue(final_call.kwargs.get("stream"))

        # Persistence identical to legacy chat: user + assistant messages.
        conversation = Conversation.objects.get(hash=done_payload["conversation_id"])
        roles = list(conversation.messages.values_list("role", flat=True))
        self.assertEqual(roles, ["user", "assistant"])
        self.assertEqual(conversation.messages.last().content, "Starting Inception!")

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_stream_preserves_ai_subtitles_marker(self, mock_prompt, mock_client):
        """Sanitization must never strip the [ENABLE_AI_SUBTITLES(:lang)] marker."""
        mock_prompt.return_value = "System prompt"

        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message = Mock()
        mock_response.choices[0].message.content = (
            "Enabling English subtitles now! [ENABLE_AI_SUBTITLES:en]"
        )
        mock_response.choices[0].message.tool_calls = None
        mock_client.return_value.chat.completions.create.return_value = mock_response

        response, events = self._post_stream({"message": "subtitles please"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        done_payload = events[-1][1]
        self.assertIn("[ENABLE_AI_SUBTITLES:en]", done_payload["message"])

    @patch("agent.views.get_agent_client")
    @patch("agent.views.get_system_prompt")
    def test_stream_error_event_on_llm_failure(self, mock_prompt, mock_client):
        """LLM failures surface as an SSE error event, same message as legacy 500."""
        mock_prompt.return_value = "System prompt"
        mock_client.return_value.chat.completions.create.side_effect = Exception(
            "API Error"
        )

        response, events = self._post_stream({"message": "Hi"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][0], "error")
        self.assertEqual(
            events[0][1],
            {"error": "Failed to get response from agent"},
        )


class ExecuteToolRequestTestCase(TestCase):
    """execute_tool passes the request explicitly (no ._request side-channel)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="tooluser", password="testpass123"
        )
        self.request = Mock()
        self.request.user = self.user

    def test_get_watch_stats_uses_request_and_seconds(self):
        # 2h movie, watched 95% (durations are stored in SECONDS).
        movie = Movie.objects.create(title="Long Movie", duration=7200, hidden=False)
        Progress.objects.create(user=self.user, movie=movie, time=6900)

        result = execute_tool("get_watch_stats", {}, self.user, request=self.request)

        self.assertEqual(result["total_movies_watched"], 1)
        self.assertEqual(result["total_watch_time_minutes"], 120)
        self.assertEqual(result["total_watch_time_hours"], 2.0)

    def test_get_watch_stats_without_request_errors(self):
        result = execute_tool("get_watch_stats", {}, self.user)

        self.assertEqual(result, {"error": "User must be authenticated"})

    def test_smart_watchlist_add_with_request(self):
        movie = Movie.objects.create(title="Queued", duration=3600, hidden=False)

        result = execute_tool(
            "smart_watchlist",
            {"action": "add", "movie_hash": movie.hash},
            self.user,
            request=self.request,
        )

        self.assertTrue(result["success"])
        self.assertTrue(
            WatchList.objects.filter(user=self.user, movie=movie).exists()
        )

    def test_create_playlist_without_request_errors(self):
        result = execute_tool("create_playlist", {"name": "Mine"}, self.user)

        self.assertFalse(result["success"])
        self.assertIn("authenticated", result["error"])


class DiscoveryToolsTestCase(TestCase):
    """The four discovery tools: shape, hidden-mode respect, limit clamping."""

    def setUp(self):
        self.user = User.objects.create_user("disc-user", password="pw")
        self.admin = User.objects.create_user(
            "disc-admin", password="pw", is_superuser=True
        )
        self.genre = Genre.objects.create(name="Documentary", hidden=False)
        self.public = []
        for index in range(6):
            movie = Movie.objects.create(
                title=f"Discovery Public {index}",
                hidden=False,
                tmdb_rating=8.5,
                views=0,
                duration=5400,
            )
            movie.genre.add(self.genre)
            self.public.append(movie)
        self.hidden_movie = Movie.objects.create(
            title="Discovery Hidden",
            hidden=True,
            tmdb_rating=9.9,
            views=0,
            duration=3600,
        )
        self.hidden_movie.genre.add(self.genre)

    def test_schema_exposes_twenty_tools(self):
        from agent.tools import TOOLS

        self.assertEqual(len(TOOLS), 20)

    def test_every_schema_tool_has_a_dispatch(self):
        from agent.tools import TOOLS

        for entry in TOOLS:
            name = entry["function"]["name"]
            with self.subTest(tool=name):
                # An unknown name returns None; a wired one must not.
                self.assertIsNotNone(
                    execute_tool(name, {}, self.user),
                    f"{name} has a schema entry but no dispatch branch",
                )

    def test_unknown_tool_still_returns_none(self):
        self.assertIsNone(execute_tool("no_such_tool", {}, self.user))

    def test_surprise_me_shape_and_navigation_url(self):
        result = execute_tool("surprise_me", {}, self.user)

        self.assertIn("title", result)
        self.assertIn("reason", result)
        self.assertTrue(result["url"].startswith("/player/"))
        self.assertEqual(result["url"], f"/player/{result['hash']}")

    def test_surprise_me_is_stable_within_the_day(self):
        first = execute_tool("surprise_me", {}, self.user)
        second = execute_tool("surprise_me", {}, self.user)

        self.assertEqual(first["hash"], second["hash"])

    def test_surprise_me_passes_mood_through(self):
        result = execute_tool("surprise_me", {"mood": "cozy"}, self.user)

        self.assertEqual(result["mood"], "cozy")

    def test_surprise_me_never_returns_hidden_for_regular_user(self):
        for _ in range(5):
            result = execute_tool("surprise_me", {}, self.user)
            self.assertNotEqual(result.get("hash"), self.hidden_movie.hash)

    def test_hidden_gems_shape_and_clamping(self):
        result = execute_tool("get_hidden_gems", {"limit": 99}, self.user)

        self.assertIsInstance(result, list)
        self.assertLessEqual(len(result), 10)
        self.assertIn("tmdb_rating", result[0])
        self.assertTrue(result[0]["url"].startswith("/player/"))

    def test_hidden_gems_excludes_hidden_for_regular_user(self):
        result = execute_tool("get_hidden_gems", {"limit": 10}, self.user)
        hashes = {item["hash"] for item in result}

        self.assertNotIn(self.hidden_movie.hash, hashes)

    def test_hidden_gems_regular_user_cannot_opt_into_hidden(self):
        result = execute_tool(
            "get_hidden_gems", {"limit": 10, "hidden": True}, self.user
        )
        hashes = {item["hash"] for item in result}

        self.assertNotIn(self.hidden_movie.hash, hashes)

    def test_coverage_stats_shape(self):
        result = execute_tool("get_coverage_stats", {}, self.user)

        for key in ("overall_pct", "seen", "total", "libraries"):
            self.assertIn(key, result)
        self.assertIn("least_explored_genres", result)

    def test_coverage_counts_watched_titles(self):
        Progress.objects.create(user=self.user, movie=self.public[0], time=120)
        result = execute_tool("get_coverage_stats", {}, self.user)

        self.assertGreaterEqual(result["seen"], 1)

    def test_explore_deck_shape_and_clamping(self):
        result = execute_tool("get_explore_deck", {"limit": 99}, self.user)

        self.assertIsInstance(result, list)
        self.assertLessEqual(len(result), 10)
        self.assertTrue(result[0]["url"].startswith("/player/"))

    def test_explore_deck_excludes_hidden_for_regular_user(self):
        result = execute_tool("get_explore_deck", {"limit": 10}, self.user)
        hashes = {item["hash"] for item in result}

        self.assertNotIn(self.hidden_movie.hash, hashes)

    def test_duration_is_rendered_in_minutes(self):
        result = execute_tool("surprise_me", {}, self.user)

        # Durations are stored in SECONDS; 5400s must read as 90 min.
        self.assertRegex(result["duration"], r"^\d+ min$")
        self.assertIn(result["duration"], {"90 min", "60 min"})


class DiscoveryToolNavigationTestCase(TestCase):
    """surprise_me returns an object, so it needs its own auto-nav rule."""

    def test_single_object_tool_navigates(self):
        from agent.views import _resolve_auto_navigation

        result = {"title": "X", "hash": "abc", "url": "/player/abc"}
        self.assertEqual(
            _resolve_auto_navigation("surprise_me", result, None), "/player/abc"
        )

    def test_list_tools_still_navigate_to_first_result(self):
        from agent.views import _resolve_auto_navigation

        result = [{"url": "/player/first"}, {"url": "/player/second"}]
        self.assertEqual(
            _resolve_auto_navigation("advanced_search", result, None),
            "/player/first",
        )

    def test_deck_tool_does_not_hijack_navigation(self):
        from agent.views import _resolve_auto_navigation

        result = [{"url": "/player/a"}, {"url": "/player/b"}]
        self.assertIsNone(
            _resolve_auto_navigation("get_explore_deck", result, None)
        )
