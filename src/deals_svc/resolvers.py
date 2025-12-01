"""GraphQL resolvers for the deals service.

This module implements the GraphQL API for the deals service, providing:
    - Queries: Read operations (get all deals, get deal by ID)
    - Mutations: Write operations (add deal, delete deal)
    - Subscriptions: Real-time updates (deal lifecycle events)
    - Federation: Entity resolution (for Apollo Federation composition)

GraphQL Architecture:
    Strawberry generates the GraphQL schema from Python classes decorated with
    @strawberry.type, @strawberry.field, @strawberry.mutation, etc. This provides
    a type-safe, Pythonic way to build GraphQL APIs.

Federation Pattern:
    The Deal type is marked with @strawberry.federation.type(keys=["id"]) which:
        1. Makes it an entity in Apollo Federation terms
        2. Enables other services to reference and extend it
        3. Requires a resolve_reference method for entity resolution
    
    The trading service extends Deal with a trades field, composing a unified graph.

Resolver Pattern:
    Each resolver method receives an Info object providing access to:
        - context: GraphQLContext with database clients
        - field_name: Name of the field being resolved
        - return_type: Expected return type for validation
    
    Resolvers are async to efficiently handle I/O operations (database queries).

Error Handling Philosophy:
    Resolvers catch exceptions and return sensible defaults (empty lists, None)
    rather than crashing. This provides better UX - partial data is better than
    total failure. Errors are logged for debugging.
"""

import asyncio
import json
from datetime import datetime
from typing import AsyncGenerator, List, Optional

import strawberry
from strawberry.types import Info

try:
    # Local development import path
    from service.context import GraphQLContext
    from service.datasources import MongoDBClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment import path
    from src.service.context import GraphQLContext
    from src.service.datasources import MongoDBClient

# Import Pydantic models for validation
from .models import Deal as DealModel, DealEvent as DealEventModel

# Import deal generation helpers
from .origination import generate_random_deal_data, create_and_publish_deal


@strawberry.federation.type(keys=["id"])
class Deal:
    """GraphQL type for Deal entity with Apollo Federation support.
    
    This is the GraphQL representation of a Deal. It mirrors the Pydantic model
    but is decorated with @strawberry.federation.type to enable federation.
    
    Federation Key Design:
        The @keys=["id"] annotation tells Apollo Federation that:
            1. Deal can be uniquely identified by its id field
            2. Other services can reference Deal by id
            3. The gateway will call resolve_reference to fetch Deal details
    
    Extension by Trading Service:
        The trading service extends this Deal type with a trades field:
            extend type Deal @key(fields: "id") {
                id: ID! @external
                trades: [Trade!]!
            }
        This composition allows querying:
            query {
                deals {
                    id
                    amount
                    borrower
                    trades {  # Resolved by trading service
                        amount
                        price
                    }
                }
            }
    
    Fields:
        All fields mirror the Pydantic Deal model for consistency.
    """

    id: str
    amount: float
    borrower: str
    status: str
    interest_rate: float
    term_months: int
    created_at: str
    updated_at: str

    @classmethod
    async def resolve_reference(cls, id: str, info: Info[GraphQLContext, None]) -> Optional["Deal"]:
        """Resolve Deal entity by reference for Apollo Federation.
        
        This method is called by the Apollo Gateway when another service references
        a Deal. For example, when the trading service needs to resolve a Deal to
        add its trades field, the gateway calls this method with just the id.
        
        Federation Entity Resolution Flow:
            1. Trading service returns: {"__typename": "Deal", "id": "123"}
            2. Gateway sees the __typename and knows to query deals-svc
            3. Gateway calls this resolve_reference method with id="123"
            4. This method fetches the full Deal from MongoDB
            5. Gateway merges the result with data from trading service
        
        Args:
            id: The deal ID to resolve (provided by the gateway)
            info: GraphQL execution info with context
        
        Returns:
            Deal object if found, None if not found or error
        
        Error Handling:
            Returns None rather than raising exceptions to provide partial results.
            For example, if a deal was deleted, the gateway can still return data
            from other services instead of failing the entire request.
        
        Example Federation Query:
            # User queries gateway:
            query {
                trades {
                    deal {  # Gateway calls resolve_reference to fetch Deal
                        borrower
                        amount
                    }
                }
            }
        """
        context = info.context
        try:
            # Get MongoDB client from context
            mongodb_client = context["mongodb"]
            
            # Fetch deal by ID
            deal_data = await mongodb_client.find_by_id("deals", id)
            
            if not deal_data:
                return None
            
            # Map MongoDB document to Pydantic model structure
            # This ensures field presence and provides defaults
            deal_dict = {
                "id": deal_data.get("_id", ""),
                "amount": deal_data.get("amount", 0.0),
                "borrower": deal_data.get("borrower", ""),
                "status": deal_data.get("status", "pending"),
                "interest_rate": deal_data.get("interest_rate", 0.0),
                "term_months": deal_data.get("term_months", 0),
                "created_at": deal_data.get("created_at", ""),
                "updated_at": deal_data.get("updated_at", ""),
            }
            
            # Validate using Pydantic domain model
            # This ensures data integrity and type correctness
            deal_model = DealModel.model_validate(deal_dict)
            
            # Convert to GraphQL type (Strawberry Deal)
            return cls(**deal_model.model_dump())
            
        except Exception as e:
            # Log error for debugging but return None for graceful degradation
            print(f"Error resolving deal reference: {e}")
            return None


@strawberry.type
class DealEvent:
    """GraphQL type for deal events in subscriptions.
    
    Represents a single event in the deal lifecycle, used by the deal_updates
    subscription to notify clients of changes.
    
    Fields:
        event_type: Type of change ("ADD", "UPDATE", "DELETE")
        deal: The deal that changed (complete Deal object)
    """

    event_type: str
    deal: Deal


@strawberry.type
class Query:
    """GraphQL Query root type for deals service.
    
    Defines read-only operations available in the GraphQL schema. Currently
    provides a single query for fetching all deals.
    
    Future queries could include:
        - deal(id: ID!): Get a single deal by ID
        - dealsByBorrower(borrower: String!): Filter by borrower
        - dealsByStatus(status: String!): Filter by status
    """
    
    @strawberry.field
    async def deals(self, info: Info[GraphQLContext, None]) -> List[Deal]:
        """Fetch all deals from the database.
        
        Returns every deal in the system, regardless of status. Useful for:
            - Dashboard displays showing entire pipeline
            - Administrative interfaces
            - Reports and analytics
        
        Args:
            info: GraphQL execution info providing context
        
        Returns:
            List of Deal objects (empty list on error)
        
        Example Query:
            query {
                deals {
                    id
                    amount
                    borrower
                    status
                    interestRate
                    termMonths
                    createdAt
                }
            }
        
        Performance Consideration:
            Returns all deals without pagination. For production with large datasets,
            consider adding pagination arguments:
                deals(limit: Int, offset: Int): [Deal!]!
        """
        context = info.context
        try:
            # Get MongoDB client from context
            mongodb_client = context["mongodb"]
            
            # Fetch all deals from MongoDB
            deals_data = await mongodb_client.find("deals")
            
            # Convert each MongoDB document to a GraphQL Deal
            deals = []
            for deal_data in deals_data:
                # Map MongoDB document to Pydantic model structure
                deal_dict = {
                    "id": deal_data.get("_id", ""),
                    "amount": deal_data.get("amount", 0.0),
                    "borrower": deal_data.get("borrower", ""),
                    "status": deal_data.get("status", "pending"),
                    "interest_rate": deal_data.get("interest_rate", 0.0),
                    "term_months": deal_data.get("term_months", 0),
                    "created_at": deal_data.get("created_at", ""),
                    "updated_at": deal_data.get("updated_at", ""),
                }
                
                # Validate using Pydantic domain model
                deal_model = DealModel.model_validate(deal_dict)
                
                # Convert to GraphQL type
                deals.append(Deal(**deal_model.model_dump()))
            
            return deals
            
        except Exception as e:
            # Log error but return empty list for graceful degradation
            print(f"Error fetching deals: {e}")
            return []


@strawberry.type
class Mutation:
    """GraphQL Mutation root type for deals service.
    
    Defines write operations available in the GraphQL schema. Mutations:
        - Modify system state (create, update, delete)
        - Publish events for cross-service communication
        - Return the affected entity or a success indicator
    
    Event-Driven Pattern:
        Each mutation that changes a deal also publishes an event to Redis Streams.
        This enables:
            - Trading service to react (generate trades for new deals)
            - GraphQL subscriptions to notify clients in real-time
            - Audit logs and event sourcing patterns
    
    Transaction Consistency:
        The current implementation is eventually consistent - the mutation may
        succeed but event publishing could fail. For strict consistency, consider:
            - Two-phase commit
            - Saga pattern
            - Outbox pattern
    """
    
    @strawberry.mutation
    async def add_deal(
        self,
        info: Info[GraphQLContext, None],
        amount: float,
        borrower: str,
        interest_rate: float,
        term_months: int
    ) -> Deal:
        """Create a new deal in the system.
        
        This mutation:
            1. Creates a deal document in MongoDB with status="pending"
            2. Publishes an ADD event to Redis stream
            3. Returns the created deal
        
        The ADD event triggers:
            - Trading service generates trades to fill the deal
            - GraphQL subscriptions notify connected clients
        
        Args:
            info: GraphQL execution info
            amount: Total loan amount in dollars
            borrower: Name of the borrowing entity
            interest_rate: Annual interest rate as percentage (e.g., 5.75)
            term_months: Loan term in months (e.g., 36)
        
        Returns:
            The created Deal object
        
        Raises:
            Exception: If creation fails (database error, validation error, etc.)
        
        Example Mutation:
            mutation {
                addDeal(
                    amount: 50000.00
                    borrower: "Acme Corporation"
                    interestRate: 6.5
                    termMonths: 48
                ) {
                    id
                    amount
                    borrower
                    status
                }
            }
        
        Design Decision - Auto-set Fields:
            Some fields are automatically set by the mutation:
                - status: Always starts as "pending"
                - created_at: Current UTC timestamp
                - updated_at: Current UTC timestamp (same as created_at initially)
        """
        context = info.context
        try:
            # Generate current timestamp for audit fields
            now = datetime.utcnow().isoformat() + "Z"
            
            # Build deal document for MongoDB
            deal_data = {
                "amount": amount,
                "borrower": borrower,
                "status": "",  # No status until trading service captures it
                "interest_rate": interest_rate,
                "term_months": term_months,
                "created_at": now,
                "updated_at": now
            }
            
            # Get clients from context
            mongodb_client = context["mongodb"]
            redis_client = context["redis"]

            # Step 1: Persist deal to MongoDB
            deal_id = await mongodb_client.insert_one("deals", deal_data)
            deal_data["_id"] = deal_id  # Add generated ID for event
            
            # Step 2: Publish ADD event to Redis stream
            # Other services subscribe to this stream and react to new deals
            await redis_client.publish("deals:stream", {
                "event_type": "ADD",
                "deal": json.dumps(deal_data)  # Serialize deal as JSON
            })
            
            # Step 3: Validate and convert to GraphQL type
            deal_model = DealModel.model_validate(
                {
                    "id": deal_id,
                    "amount": amount,
                    "borrower": borrower,
                    "status": "",  # No status until trading service captures it
                    "interest_rate": interest_rate,
                    "term_months": term_months,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            return Deal(**deal_model.model_dump())
            
        except Exception as e:
            # Log error and re-raise for GraphQL error response
            print(f"Error adding deal: {e}")
            raise Exception(f"Failed to add deal: {str(e)}")
    
    @strawberry.mutation
    async def create_deals(
        self,
        info: Info[GraphQLContext, None],
        count: int
    ) -> List[Deal]:
        """Create multiple deals with staggered timing.
        
        This mutation creates N deals with a 1-second delay between each deal,
        simulating a realistic deal origination flow. Each deal:
            1. Has randomly generated data (amount, borrower, interest rate, term)
            2. Is persisted to MongoDB
            3. Triggers an ADD event to Redis stream (for trading service)
        
        Use Cases:
            - Testing the system with a known number of deals
            - Demonstrating the deal-to-trade flow
            - Performance testing with controlled load
            - End-to-end testing scenarios
        
        Args:
            info: GraphQL execution info
            count: Number of deals to create (must be positive)
        
        Returns:
            List[Deal]: All created deals (returned after all are created)
        
        Raises:
            Exception: If count is invalid or creation fails
        
        Example Mutation:
            mutation {
                createDeals(count: 5) {
                    id
                    amount
                    borrower
                    status
                    interestRate
                    termMonths
                    createdAt
                }
            }
        
        Timing Behavior:
            - Creating 5 deals takes approximately 5 seconds (1 second per deal)
            - The mutation returns only after ALL deals are created
            - Each deal is immediately available for querying after creation
        
        Design Decision - Staggered Timing:
            We create deals with 1-second delays to:
                - Simulate realistic deal flow (not a burst)
                - Give trading service time to process each deal
                - Make event streams observable during testing
                - Avoid overwhelming downstream services
        
        Note:
            This mutation is async and will hold the GraphQL connection open
            for the duration (count seconds). Consider adding a maximum count
            limit in production to prevent overly long requests.
        """
        context = info.context
        
        # Validate count parameter
        if count <= 0:
            raise Exception("Count must be a positive integer")
        
        if count > 100:
            raise Exception("Count cannot exceed 100 deals per request")
        
        created_deals: List[Deal] = []
        
        try:
            # Create deals with 1-second stagger
            for i in range(count):
                # Step 1: Generate random deal data
                deal_data = generate_random_deal_data()
                
                # Step 2: Persist to MongoDB and publish to Redis
                deal_id = await create_and_publish_deal(deal_data)
                
                # Log for observability
                print(f"Created deal {i+1}/{count}: {deal_id} - {deal_data['borrower']} - ${deal_data['amount']:,.2f}")
                
                # Step 3: Convert to GraphQL type and add to results
                deal_model = DealModel.model_validate({
                    "id": deal_id,
                    "amount": deal_data["amount"],
                    "borrower": deal_data["borrower"],
                    "status": deal_data["status"],
                    "interest_rate": deal_data["interest_rate"],
                    "term_months": deal_data["term_months"],
                    "created_at": deal_data["created_at"],
                    "updated_at": deal_data["updated_at"],
                })
                created_deals.append(Deal(**deal_model.model_dump()))
                
                # Step 4: Wait 1 second before creating next deal (except after last)
                if i < count - 1:  # Don't wait after the last deal
                    await asyncio.sleep(1.0)
            
            return created_deals
            
        except Exception as e:
            # Log error and re-raise for GraphQL error response
            print(f"Error creating deals: {e}")
            raise Exception(f"Failed to create deals: {str(e)}")
    
    @strawberry.mutation
    async def delete_deal(self, info: Info[GraphQLContext, None], id: str) -> bool:
        """Delete a deal from the system.
        
        This mutation:
            1. Fetches the deal to be deleted (for event publishing)
            2. Deletes the deal from MongoDB
            3. Publishes a DELETE event to Redis stream
            4. Returns success indicator
        
        Args:
            info: GraphQL execution info
            id: MongoDB ObjectId of the deal to delete (as string)
        
        Returns:
            bool: True if deal was deleted, False if not found or error
        
        Example Mutation:
            mutation {
                deleteDeal(id: "507f1f77bcf86cd799439011")
            }
        
        Use Cases:
            - Admin cancels an invalid deal
            - System cleanup of test data
            - Deal was entered in error
        
        Design Decision - Fetch Before Delete:
            We fetch the deal before deleting to include its data in the DELETE
            event. This allows subscribers (like audit logs) to know what was
            deleted, not just that something was deleted.
        
        Note:
            Returns False rather than raising exceptions for not-found scenarios.
            This makes the mutation idempotent - deleting a non-existent deal
            succeeds (returns False) rather than erroring.
        """
        context = info.context
        try:
            # Get clients from context
            mongodb_client = context["mongodb"]
            redis_client = context["redis"]

            # Fetch deal before deleting (needed for event)
            deal_data = await mongodb_client.find_by_id("deals", id)
            
            # Delete from MongoDB
            deleted = await mongodb_client.delete_by_id("deals", id)
            
            # If delete succeeded and we have the deal data, publish event
            if deleted and deal_data:
                # Publish DELETE event to Redis stream
                await redis_client.publish("deals:stream", {
                    "event_type": "DELETE",
                    "deal": json.dumps(deal_data)  # Include what was deleted
                })
            
            return deleted
            
        except Exception as e:
            # Log error but return False for graceful handling
            print(f"Error deleting deal: {e}")
            return False


@strawberry.type
class Subscription:
    """GraphQL Subscription root type for deals service.
    
    Subscriptions enable real-time updates to clients over WebSocket connections.
    Instead of polling the API repeatedly, clients open a subscription and receive
    updates as they happen.
    
    How Subscriptions Work:
        1. Client opens WebSocket connection to /graphql
        2. Sends subscription query
        3. Server returns async generator yielding events
        4. Each yielded event is sent to client over WebSocket
        5. Connection stays open until client disconnects
    
    Implementation Pattern:
        Subscriptions are async generators (async def with yield). The generator:
            - Subscribes to Redis Stream
            - Yields events as they arrive
            - Runs until client disconnects or error occurs
    
    Use Cases:
        - Live dashboards showing deal pipeline
        - Admin interfaces monitoring system activity
        - Automated systems reacting to deal changes
        - Real-time notifications for users
    """
    
    @strawberry.subscription
    async def deal_updates(
        self,
        info: Info[GraphQLContext, None],
        from_id: Optional[str] = None,
    ) -> AsyncGenerator[DealEvent, None]:
        """Subscribe to real-time deal lifecycle events.
        
        This subscription streams deal changes (add/update/delete) to clients in
        real-time. Events come from the "deals:stream" Redis Stream, which is
        populated by mutations and the origination service.
        
        Replay Capability:
            The from_id parameter enables event replay. Clients can:
                - Start with "$" to receive only new events (default)
                - Start with "0" to replay entire history
                - Start with a specific ID to resume from that point
            
            This is useful for:
                - Recovering from disconnections (resume where you left off)
                - Catching up on missed events
                - Debugging (replay historical events)
        
        Args:
            info: GraphQL execution info providing context
            from_id: Redis Stream ID to start after (optional)
                    - None or "$": Only new events (default)
                    - "0": Replay all events from beginning
                    - "1234567890-0": Start after this specific message
        
        Yields:
            DealEvent objects with event_type and deal data
        
        Example Subscription:
            subscription {
                dealUpdates {
                    eventType
                    deal {
                        id
                        amount
                        borrower
                        status
                    }
                }
            }
        
        Example with Replay:
            subscription {
                dealUpdates(fromId: "0") {  # Replay all events
                    eventType
                    deal { id }
                }
            }
        
        Event Flow:
            Origination/Mutation → MongoDB → Redis Stream → This Subscription → Client
        
        Performance Consideration:
            Each subscription holds an open WebSocket connection and Redis stream
            consumer. Monitor connection counts in production and consider:
                - Rate limiting subscriptions per client
                - Subscription timeouts for idle connections
                - Connection pooling strategies
        
        Error Handling:
            - JSON decode errors: Logged and skipped (bad events don't crash subscription)
            - Redis errors: Handled by subscribe_stream (automatic retry)
            - Client disconnects: Cleanup handled by Strawberry/WebSocket layer
        """
        context = info.context
        redis_client = context["redis"]
        stream_name = "deals:stream"

        # Determine starting point in the stream
        # "$" means "only new messages from now on"
        start_id = from_id or "$"

        # Subscribe to Redis Stream as an async generator
        # This yields (message_id, message_data) tuples as events arrive
        async for _message_id, message_data in redis_client.subscribe_stream(
            stream_name=stream_name,
            start_id=start_id,
            block_ms=1000,  # Block up to 1 second waiting for new messages
            count=10,  # Read up to 10 messages per batch
        ):
            # Extract event type and deal data from Redis message
            event_type = message_data.get("event_type", "")
            deal_json = message_data.get("deal", "{}")

            try:
                # Parse JSON-encoded deal data
                deal_data = json.loads(deal_json)
                
                # Map to Pydantic model structure
                deal_dict = {
                    "id": deal_data.get("_id", ""),
                    "amount": deal_data.get("amount", 0.0),
                    "borrower": deal_data.get("borrower", ""),
                    "status": deal_data.get("status", "pending"),
                    "interest_rate": deal_data.get("interest_rate", 0.0),
                    "term_months": deal_data.get("term_months", 0),
                    "created_at": deal_data.get("created_at", ""),
                    "updated_at": deal_data.get("updated_at", ""),
                }
                
                # Validate with Pydantic
                deal_model = DealModel.model_validate(deal_dict)
                
                # Convert to GraphQL type
                deal = Deal(**deal_model.model_dump())

                # Yield event to client (sent over WebSocket)
                yield DealEvent(
                    event_type=event_type,
                    deal=deal,
                )
                
            except json.JSONDecodeError as exc:
                # Malformed event - log and skip (don't crash subscription)
                print(f"Error parsing deal JSON: {exc}")
                continue

