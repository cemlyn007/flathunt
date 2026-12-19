import pydantic
import pydantic.alias_generators


class CamelCaseModel(pydantic.BaseModel):
    """Base for models of Rightmove's JSON responses.

    Rightmove adds fields without notice, so unknown fields are ignored rather
    than failing a whole search. A renamed field therefore looks like a missing
    one. Declare any field the pipelines read without a default, using
    ``T | None`` if Rightmove sends null for it, so that losing it raises
    instead of quietly reading as unknown.
    """

    model_config = pydantic.ConfigDict(
        alias_generator=pydantic.alias_generators.to_camel,
        populate_by_name=True,
        from_attributes=True,
        serialize_by_alias=True,
        extra="ignore",
    )
