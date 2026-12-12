import json

from django.core.serializers.json import DjangoJSONEncoder


def normalize_metadata(metadata):
    return json.loads(
        json.dumps(
            metadata or {},
            cls=DjangoJSONEncoder,
        )
    )