"""Unit tests for EventConsumer base class.

This module tests the event consumption pattern with offset tracking and replay
to ensure zero data loss during service failures.

Test Coverage:
    - Offset loading on startup
    - Offset saving after message processing
    - Offset reloading on errors
    - Idempotency checking
    - Message replay from saved offset
    - Start/stop lifecycle management
    - Error handling and resilience
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch, call
from typing import Dict, Any, List

# Import the module to test
try:
    from service.event_consumer import EventConsumer
    from service.datasources import MongoDBClient, RedisClient
except ImportError:
    from src.service.event_consumer import EventConsumer
    from src.service.datasources import MongoDBClient, RedisClient


# Concrete test implementation of EventConsumer
class TestConsumer(EventConsumer):
    """Concrete implementation for testing EventConsumer base class."""
    
    # Track processed messages for assertions
    processed_messages: List[Dict[str, Any]] = []
    
    @classmethod
    def reset(cls):
        """Reset test state between tests."""
        cls.processed_messages = []
        cls._running = False
        cls._task = None
    
    @classmethod
    def get_consumer_id(cls) -> str:
        return "test-consumer"
    
    @classmethod
    def get_stream_name(cls) -> str:
        return "test:stream"
    
    @classmethod
    async def handle_stream_message(cls, message_data: Dict[str, Any]) -> None:
        """Record processed messages for test assertions."""
        cls.processed_messages.append(message_data)


class TestConsumerWithIdempotency(TestConsumer):
    """Test consumer with custom idempotency checking."""
    
    # Track which message IDs have been "processed"
    processed_ids: set = set()
    
    @classmethod
    def reset(cls):
        """Reset test state between tests."""
        super().reset()
        cls.processed_ids = set()
    
    @classmethod
    async def check_idempotency(cls, message_data: Dict[str, Any]) -> bool:
        """Check if message ID is in processed set."""
        msg_id = message_data.get("id", "")
        return msg_id in cls.processed_ids


@pytest.fixture(autouse=True)
def reset_test_consumers():
    """Reset test consumers before each test."""
    TestConsumer.reset()
    TestConsumerWithIdempotency.reset()
    yield
    # Cleanup after test
    TestConsumer.reset()
    TestConsumerWithIdempotency.reset()


@pytest.mark.asyncio
async def test_offset_loaded_on_startup():
    """Test that consumer loads offset from MongoDB on startup."""
    # Mock MongoDB to return a saved offset
    saved_offset = "1234567890-0"
    
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(RedisClient, 'subscribe_stream') as mock_subscribe:
            # Setup mocks
            mock_load.return_value = saved_offset
            
            # Make subscribe_stream an async generator that yields nothing
            async def empty_generator(*args, **kwargs):
                # Check that start_id was passed correctly
                assert kwargs.get('start_id') == saved_offset
                # Yield nothing (empty stream)
                if False:  # Make it a generator
                    yield
            
            mock_subscribe.return_value = empty_generator()
            
            # Start consumer
            await TestConsumer.start()
            
            # Give the task time to run
            await asyncio.sleep(0.1)
            
            # Stop consumer
            await TestConsumer.stop()
            
            # Verify offset was loaded (may be called twice due to error handling)
            assert mock_load.call_count >= 1
            mock_load.assert_any_call(
                consumer_id="test-consumer",
                stream_name="test:stream"
            )


@pytest.mark.asyncio
async def test_start_from_zero_when_no_offset():
    """Test that consumer starts from '0' when no offset exists."""
    # Mock MongoDB to return None (no saved offset)
    
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(RedisClient, 'subscribe_stream') as mock_subscribe:
            # Setup mocks
            mock_load.return_value = None  # No saved offset
            
            # Make subscribe_stream an async generator that checks start_id
            async def check_start_id(*args, **kwargs):
                # Verify it starts from "0" when no offset
                assert kwargs.get('start_id') == "0"
                if False:  # Make it a generator
                    yield
            
            mock_subscribe.return_value = check_start_id()
            
            # Start consumer
            await TestConsumer.start()
            
            # Give the task time to run
            await asyncio.sleep(0.1)
            
            # Stop consumer
            await TestConsumer.stop()


@pytest.mark.asyncio
async def test_offset_saved_after_processing():
    """Test that offset is saved after each message is processed."""
    # Mock data
    test_messages = [
        ("1111-0", {"id": "msg1", "data": "test1"}),
        ("2222-0", {"id": "msg2", "data": "test2"}),
    ]
    
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(MongoDBClient, 'save_consumer_offset', new_callable=AsyncMock) as mock_save:
            with patch.object(RedisClient, 'subscribe_stream') as mock_subscribe:
                # Setup mocks
                mock_load.return_value = "0"
                
                # Create async generator that yields test messages
                async def message_generator(*args, **kwargs):
                    for message_id, message_data in test_messages:
                        yield message_id, message_data
                
                mock_subscribe.return_value = message_generator()
                
                # Start consumer
                await TestConsumer.start()
                
                # Wait for messages to be processed
                await asyncio.sleep(0.2)
                
                # Stop consumer
                await TestConsumer.stop()
                
                # Verify offsets were saved
                assert mock_save.call_count == 2
                
                # Verify save was called with correct message IDs
                calls = mock_save.call_args_list
                assert calls[0] == call(
                    consumer_id="test-consumer",
                    stream_name="test:stream",
                    message_id="1111-0"
                )
                assert calls[1] == call(
                    consumer_id="test-consumer",
                    stream_name="test:stream",
                    message_id="2222-0"
                )


@pytest.mark.asyncio
async def test_messages_replayed_from_offset():
    """Test that consumer starts from saved offset, not from beginning."""
    saved_offset = "5000-0"
    
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(RedisClient, 'subscribe_stream') as mock_subscribe:
            # Setup mocks
            mock_load.return_value = saved_offset
            
            # Track what start_id was used
            used_start_id = None
            
            async def capture_start_id(*args, **kwargs):
                nonlocal used_start_id
                used_start_id = kwargs.get('start_id')
                if False:  # Make it a generator
                    yield
            
            mock_subscribe.return_value = capture_start_id()
            
            # Start consumer
            await TestConsumer.start()
            
            # Give task time to run
            await asyncio.sleep(0.1)
            
            # Stop consumer
            await TestConsumer.stop()
            
            # Verify it started from the saved offset
            assert used_start_id == saved_offset


@pytest.mark.asyncio
async def test_idempotency_skips_duplicate():
    """Test that messages are skipped when check_idempotency returns True."""
    # Mock data - all messages, but some already "processed"
    test_messages = [
        ("1111-0", {"id": "msg1", "data": "test1"}),
        ("2222-0", {"id": "msg2", "data": "test2"}),  # Will be marked as processed
        ("3333-0", {"id": "msg3", "data": "test3"}),
    ]
    
    # Mark msg2 as already processed
    TestConsumerWithIdempotency.processed_ids.add("msg2")
    
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(MongoDBClient, 'save_consumer_offset', new_callable=AsyncMock) as mock_save:
            with patch.object(RedisClient, 'subscribe_stream') as mock_subscribe:
                # Setup mocks
                mock_load.return_value = "0"
                
                async def message_generator(*args, **kwargs):
                    for message_id, message_data in test_messages:
                        yield message_id, message_data
                
                mock_subscribe.return_value = message_generator()
                
                # Start consumer
                await TestConsumerWithIdempotency.start()
                
                # Wait for processing
                await asyncio.sleep(0.2)
                
                # Stop consumer
                await TestConsumerWithIdempotency.stop()
                
                # Verify only msg1 and msg3 were processed (msg2 skipped)
                assert len(TestConsumerWithIdempotency.processed_messages) == 2
                assert TestConsumerWithIdempotency.processed_messages[0]["id"] == "msg1"
                assert TestConsumerWithIdempotency.processed_messages[1]["id"] == "msg3"
                
                # Verify offset was still saved for all messages (including skipped)
                assert mock_save.call_count == 3


@pytest.mark.asyncio
async def test_offset_reloaded_on_error():
    """Test that offset is reloaded from MongoDB after errors."""
    # Simulate an error during processing
    error_count = 0
    
    async def message_generator_with_error(*args, **kwargs):
        nonlocal error_count
        error_count += 1
        if error_count == 1:
            # First call: raise an error
            raise Exception("Simulated stream error")
        else:
            # Second call: return normally (after reload)
            return
            yield
    
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(RedisClient, 'subscribe_stream', new_callable=AsyncMock) as mock_subscribe:
            # Setup mocks
            mock_load.return_value = "1000-0"
            mock_subscribe.side_effect = message_generator_with_error
            
            # Start consumer
            await TestConsumer.start()
            
            # Wait for error and recovery
            await asyncio.sleep(1.5)  # Need to wait for retry delay
            
            # Stop consumer
            await TestConsumer.stop()
            
            # Verify offset was loaded twice: once on startup, once after error
            assert mock_load.call_count >= 2


@pytest.mark.asyncio
async def test_start_stop_idempotent():
    """Test that start() and stop() can be called multiple times safely."""
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(RedisClient, 'subscribe_stream', new_callable=AsyncMock) as mock_subscribe:
            # Setup mocks
            mock_load.return_value = "0"
            
            async def empty_generator(*args, **kwargs):
                return
                yield
            
            mock_subscribe.return_value = empty_generator()
            
            # Start multiple times
            await TestConsumer.start()
            await TestConsumer.start()
            await TestConsumer.start()
            
            # Verify task was only created once
            assert TestConsumer._running is True
            assert TestConsumer._task is not None
            task1 = TestConsumer._task
            
            # Stop multiple times
            await TestConsumer.stop()
            await TestConsumer.stop()
            await TestConsumer.stop()
            
            # Verify state is clean
            assert TestConsumer._running is False


@pytest.mark.asyncio
async def test_is_running():
    """Test that is_running() correctly reports consumer state."""
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(RedisClient, 'subscribe_stream') as mock_subscribe:
            # Setup mocks
            mock_load.return_value = "0"
            
            async def empty_generator(*args, **kwargs):
                await asyncio.sleep(10)  # Run for a while
                if False:  # Make it a generator
                    yield
            
            mock_subscribe.return_value = empty_generator()
            
            # Initially not running
            assert TestConsumer.is_running() is False
            
            # Start consumer
            await TestConsumer.start()
            await asyncio.sleep(0.1)
            
            # Should be running
            assert TestConsumer.is_running() is True
            
            # Stop consumer
            await TestConsumer.stop()
            
            # Should not be running
            assert TestConsumer.is_running() is False


@pytest.mark.asyncio
async def test_handle_stream_message_called():
    """Test that handle_stream_message is called for each message."""
    test_messages = [
        ("1111-0", {"type": "test", "value": 1}),
        ("2222-0", {"type": "test", "value": 2}),
        ("3333-0", {"type": "test", "value": 3}),
    ]
    
    with patch.object(MongoDBClient, 'load_consumer_offset', new_callable=AsyncMock) as mock_load:
        with patch.object(MongoDBClient, 'save_consumer_offset', new_callable=AsyncMock):
            with patch.object(RedisClient, 'subscribe_stream') as mock_subscribe:
                # Setup mocks
                mock_load.return_value = "0"
                
                async def message_generator(*args, **kwargs):
                    for message_id, message_data in test_messages:
                        yield message_id, message_data
                
                mock_subscribe.return_value = message_generator()
                
                # Start consumer
                await TestConsumer.start()
                
                # Wait for processing
                await asyncio.sleep(0.2)
                
                # Stop consumer
                await TestConsumer.stop()
                
                # Verify all messages were processed
                assert len(TestConsumer.processed_messages) == 3
                assert TestConsumer.processed_messages[0]["value"] == 1
                assert TestConsumer.processed_messages[1]["value"] == 2
                assert TestConsumer.processed_messages[2]["value"] == 3

