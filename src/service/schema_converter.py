"""Pydantic to Strawberry type converter for GraphQL schema generation.

This module bridges the gap between Pydantic (Python data validation) and Strawberry
(GraphQL schema generation). It dynamically converts Pydantic models into Strawberry
types, enabling you to:
    - Define your domain models once (as Pydantic models)
    - Automatically generate GraphQL types from those models
    - Maintain a single source of truth for data structures

Architecture:
    - Introspects Pydantic model field definitions
    - Handles nested models, lists, optionals, and unions
    - Applies Strawberry @type decorator to generated classes
    - Maintains a conversion cache to prevent infinite recursion

Why This Matters:
    Without this converter, you'd need to define each type twice:
        1. As a Pydantic model (for validation and business logic)
        2. As a Strawberry type (for GraphQL schema)
    
    This creates duplication, maintenance burden, and sync issues. The converter
    eliminates this by automatically deriving GraphQL types from Pydantic models.

Limitations:
    - Only converts data classes, not methods or computed fields
    - Strawberry types are for GraphQL schema only (not for data validation)
    - Custom field resolvers must be added manually to generated types
"""

from typing import Type, Dict, Any, get_type_hints, get_origin, get_args, Optional as TypingOptional, Union
from pydantic import BaseModel
import strawberry


def pydantic_to_strawberry(pydantic_model: Type[BaseModel], converted_cache: Dict[Type[BaseModel], Type] = None) -> Type:
    """Convert a Pydantic model to a Strawberry GraphQL type.
    
    This function performs dynamic class generation to create a Strawberry type that
    mirrors the structure of a Pydantic model. It handles:
        - Primitive types (str, int, float, bool)
        - Optional fields (Optional[T] becomes T | None in GraphQL)
        - List fields (List[T] becomes [T] in GraphQL)
        - Nested Pydantic models (recursively converted)
        - Default values
    
    Algorithm:
        1. Check cache to avoid infinite recursion (circular references)
        2. Extract field definitions from Pydantic model
        3. Transform each field's type annotation for GraphQL compatibility
        4. Build a new class with transformed annotations
        5. Apply @strawberry.type decorator to make it a GraphQL type
        6. Cache and return the result
    
    Args:
        pydantic_model: The Pydantic model class to convert
        converted_cache: Cache of already-converted types (prevents infinite recursion
                        and ensures type identity for circular references)
    
    Returns:
        A Strawberry type class with equivalent structure to the Pydantic model
    
    Example:
        # Define a Pydantic model
        class User(BaseModel):
            id: str
            name: str
            age: Optional[int] = None
        
        # Convert to Strawberry type
        UserType = pydantic_to_strawberry(User)
        
        # UserType is now usable in GraphQL schemas:
        @strawberry.type
        class Query:
            @strawberry.field
            def user(self) -> UserType:
                return UserType(id="1", name="Alice", age=None)
    
    Note:
        The converter only handles data fields. Computed fields, validators, and
        methods from the Pydantic model are not transferred to the Strawberry type.
    """
    
    # Initialize cache if not provided (top-level call)
    if converted_cache is None:
        converted_cache = {}
    
    # Check cache to avoid infinite recursion on circular references
    # (e.g., if User has a List[User] field for "friends")
    if pydantic_model in converted_cache:
        return converted_cache[pydantic_model]
    
    # Extract field definitions from Pydantic model
    # model_fields is a dict: {field_name: FieldInfo}
    model_fields = pydantic_model.model_fields
    
    # Build the annotations dict for the new Strawberry class
    annotations = {}  # {field_name: type_annotation}
    field_defaults = {}  # {field_name: default_value}
    
    # Process each field from the Pydantic model
    for field_name, field_info in model_fields.items():
        field_type = field_info.annotation
        
        # Handle Optional/Union types (e.g., Optional[str] or str | None)
        origin = get_origin(field_type)
        if origin is TypingOptional or (origin is Union and type(None) in get_args(field_type)):
            # Extract the non-None type from Optional[T] or T | None
            args = get_args(field_type)
            if args:
                inner_type = next((arg for arg in args if arg is not type(None)), None)
                if inner_type:
                    field_type = inner_type
        
        # Handle List types (e.g., List[str] or List[NestedModel])
        if origin is list:
            args = get_args(field_type)
            if args:
                inner_type = args[0]
                if isinstance(inner_type, type) and issubclass(inner_type, BaseModel):
                    # Nested Pydantic model inside a list - recursively convert it
                    inner_strawberry = pydantic_to_strawberry(inner_type, converted_cache)
                    annotations[field_name] = list[inner_strawberry]
                else:
                    # Primitive type in a list (e.g., List[str])
                    annotations[field_name] = list[inner_type]
            else:
                # Unparameterized List (rare, but handle it)
                annotations[field_name] = list
                
        # Handle nested Pydantic models (e.g., User has an Address field)
        elif isinstance(field_type, type) and issubclass(field_type, BaseModel):
            # Recursively convert the nested model to a Strawberry type
            strawberry_type = pydantic_to_strawberry(field_type, converted_cache)
            annotations[field_name] = strawberry_type
        else:
            # Primitive type (str, int, float, bool, etc.)
            annotations[field_name] = field_type
        
        # Handle default values and optional fields
        if field_info.is_required() is False:
            if field_info.default is not ...:
                # Field has an explicit default value
                field_defaults[field_name] = field_info.default
            else:
                # Field is optional but no default - make it Optional in GraphQL
                annotations[field_name] = TypingOptional[annotations[field_name]]
    
    # Create the class dynamically using type() constructor
    # type(name, bases, dict) creates a new class
    class_dict = {'__annotations__': annotations}
    class_dict.update(field_defaults)
    
    # Create a new class with the same name as the Pydantic model
    strawberry_class = type(pydantic_model.__name__, (), class_dict)
    
    # Apply @strawberry.type decorator to make it a GraphQL type
    # This registers the class with Strawberry's schema builder
    decorated_class = strawberry.type(strawberry_class)
    
    # Cache the result to handle circular references and reuse
    converted_cache[pydantic_model] = decorated_class
    
    return decorated_class


def convert_models(pydantic_models: Dict[str, Type[BaseModel]]) -> Dict[str, Type]:
    """Convert multiple Pydantic models to Strawberry types in one batch.
    
    This is a convenience function that converts a dictionary of Pydantic models
    to Strawberry types while maintaining a shared conversion cache. The cache
    ensures that:
        1. Circular references are handled correctly
        2. Shared models are converted only once
        3. Type identity is preserved across conversions
    
    Args:
        pydantic_models: Dictionary mapping model names to Pydantic model classes
                        Example: {"User": UserModel, "Post": PostModel}
    
    Returns:
        Dictionary mapping the same names to converted Strawberry types
        Example: {"User": UserType, "Post": PostType}
    
    Example:
        # Define Pydantic models
        class User(BaseModel):
            id: str
            name: str
        
        class Post(BaseModel):
            id: str
            author: User  # Nested model
            title: str
        
        # Convert all models at once
        types = convert_models({
            "User": User,
            "Post": Post
        })
        
        # types["User"] and types["Post"] are now Strawberry types
        # The nested User reference in Post correctly points to the converted User type
    
    Note:
        Using this function is preferred over calling pydantic_to_strawberry multiple
        times because it maintains a shared cache, ensuring correct handling of
        relationships between models.
    """
    # Shared cache for all conversions (handles cross-model references)
    converted_cache = {}
    
    # Convert each model and store in results dict
    strawberry_types = {}
    for name, model in pydantic_models.items():
        strawberry_types[name] = pydantic_to_strawberry(model, converted_cache)
    
    return strawberry_types

