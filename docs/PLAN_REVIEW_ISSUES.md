# Plan Review: Critical Issues Identified

## Issue 1: Invalid Python Module Name
**Problem**: Service name "deals-svc" contains a hyphen, which cannot be used in Python module names.
- Factory creates: `{service_name}_types` → `deals-svc_types` ❌
- Python cannot import modules with hyphens
- **Impact**: Import statement `from deals-svc_types import Deal` will fail

**Solution**: Sanitize service name (replace hyphens/underscores) or use a different naming scheme like `deals_svc_types`.

## Issue 2: Circular Dependency
**Problem**: Factory imports resolvers, but resolvers need types created by factory.
- Factory calls: `create_service(..., query_resolver=Query, ...)`
- Resolvers would need: `from deals_svc_types import Deal`
- Types are created INSIDE `create_service()` function
- **Impact**: Types don't exist when resolver classes are being defined/imported

**Solution**: Types must be created BEFORE resolvers are imported, or use a different pattern.

## Issue 3: Type Definition Timing
**Problem**: Strawberry types need to exist at module import time for proper schema generation.
- Resolver classes are defined at import time
- Type hints in resolvers need the types to exist
- Dynamic module creation happens at runtime (too late)
- **Impact**: Type hints won't resolve, schema generation may fail

**Solution**: Pre-create types module, or use lazy resolution, or keep manual type definitions.

## Issue 4: Pydantic to Strawberry Instance Conversion
**Problem**: Plan suggests converting Pydantic instances to Strawberry, but Strawberry types are classes.
- Strawberry types are classes, not instances
- Need to instantiate: `StrawberryType(**data)`
- **Impact**: Conversion approach in plan is incorrect

**Solution**: Create utility: `dict_to_strawberry(data: dict, strawberry_type: Type) -> instance`

## Issue 5: Context Helper Methods
**Problem**: Adding conversion helpers to context creates unnecessary per-request overhead.
- Context is created per request
- Helper methods would be recreated each time
- **Impact**: Inefficient, better as standalone functions

**Solution**: Use standalone utility functions instead of context methods.

## Recommended Approach: Hybrid Solution

Instead of trying to eliminate manual Strawberry types (which creates complex problems), use a **hybrid approach**:

1. **Keep manual Strawberry type definitions** in resolvers (they work fine)
2. **Use Pydantic models for validation** - Parse dicts through Pydantic first
3. **Add utility functions** for converting validated data to Strawberry instances
4. **Simplify data flow**: `dict → Pydantic (validate) → Strawberry (instantiate)`

### Benefits:
- ✅ Avoids circular dependencies
- ✅ Works with existing code structure  
- ✅ Provides validation benefits of Pydantic
- ✅ Keeps types visible and maintainable
- ✅ No complex module creation needed
- ✅ Types are available at import time

### Implementation:
1. Create `src/service/utils.py` with conversion utilities
2. Keep Strawberry types in resolvers (already working)
3. Use Pydantic models to validate MongoDB data
4. Convert validated Pydantic data to Strawberry instances using utilities

This is more practical and avoids the architectural issues.

