"""Validate the shared source contract against an actual provider-controlled run."""
import datetime as dt
import json
from pathlib import Path
import sys
import unittest

import httpx
from jsonschema import Draft202012Validator
from referencing import Registry,Resource

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"python"))
from finrun_data.sources import FinanceProvider
from test_data_sources import Upstream


class SourceContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_provider_bundle_matches_shared_schema(self):
        upstream=Upstream()
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            envelope=await FinanceProvider(client,as_of=dt.date(2026,10,15)).run("bundle",{"code":"600519","snapshot_id":"controlled.contract"})
        schemas=[json.loads(p.read_text(encoding="utf-8")) for p in (ROOT/"contracts/schemas").glob("*.schema.json")]
        registry=Registry().with_resources([(s["$id"],Resource.from_contents(s)) for s in schemas if "$id" in s])
        for schema in schemas:Draft202012Validator.check_schema(schema)
        schema=next(s for s in schemas if s.get("$id", "").endswith("source-envelope.schema.json"))
        Draft202012Validator(schema,registry=registry).validate(envelope)


if __name__=="__main__":unittest.main()
