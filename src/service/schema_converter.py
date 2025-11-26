"""Utility to convert Pydantic models to Strawberry types."""

from typing import Type, Dict, Any, get_type_hints, get_origin, get_args, Optional as TypingOptional, Union
from pydantic import BaseModel
import strawberry


def pydantic_to_strawberry(pydantic_model: Type[BaseModel], converted_cache: Dict[Type[BaseModel], Type] = None) -> Type:
    """Convert a Pydantic model to a Strawberry type."""
    
    if converted_cache is None:
        converted_cache = {}
    
    # Check cache to avoid infinite recursion
    if pydantic_model in converted_cache:
        return converted_cache[pydantic_model]
    
    # Get field annotations from Pydantic model
    model_fields = pydantic_model.model_fields
    
    # Build annotations dict for the new class
    annotations = {}
    field_defaults = {}
    
    for field_name, field_info in model_fields.items():
        field_type = field_info.annotation
        
        # Handle Optional/Union types
        origin = get_origin(field_type)
        if origin is TypingOptional or (origin is Union and type(None) in get_args(field_type)):
            # It's Optional, get the inner type
            args = get_args(field_type)
            if args:
                inner_type = next((arg for arg in args if arg is not type(None)), None)
                if inner_type:
                    field_type = inner_type
        
        # Handle List types
        if origin is list:
            args = get_args(field_type)
            if args:
                inner_type = args[0]
                if isinstance(inner_type, type) and issubclass(inner_type, BaseModel):
                    # Recursively convert nested Pydantic models
                    inner_strawberry = pydantic_to_strawberry(inner_type, converted_cache)
                    annotations[field_name] = list[inner_strawberry]
                else:
                    annotations[field_name] = list[inner_type]
            else:
                annotations[field_name] = list
        elif isinstance(field_type, type) and issubclass(field_type, BaseModel):
            # Nested Pydantic model - recursively convert
            strawberry_type = pydantic_to_strawberry(field_type, converted_cache)
            annotations[field_name] = strawberry_type
        else:
            # Primitive type
            annotations[field_name] = field_type
        
        # Handle default values
        if field_info.is_required() is False:
            if field_info.default is not ...:
                field_defaults[field_name] = field_info.default
            else:
                annotations[field_name] = TypingOptional[annotations[field_name]]
    
    # Create the class dynamically
    class_dict = {'__annotations__': annotations}
    class_dict.update(field_defaults)
    
    # Create the class
    strawberry_class = type(pydantic_model.__name__, (), class_dict)
    
    # Apply @strawberry.type decorator
    decorated_class = strawberry.type(strawberry_class)
    
    # Cache the result
    converted_cache[pydantic_model] = decorated_class
    
    return decorated_class


def convert_models(pydantic_models: Dict[str, Type[BaseModel]]) -> Dict[str, Type]:
    """Convert a dictionary of Pydantic models to Strawberry types."""
    converted_cache = {}
    strawberry_types = {}
    for name, model in pydantic_models.items():
        strawberry_types[name] = pydantic_to_strawberry(model, converted_cache)
    return strawberry_types

