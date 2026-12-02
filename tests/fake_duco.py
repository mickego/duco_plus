"""A tiny fake Duco box speaking the local HTTP API (enough for Duco Plus)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from aiohttp import web


def w(value: Any) -> dict[str, Any]:
    return {"Val": value}


def node_payload(node_id: int, ntype: str, name: str, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "Node": node_id,
        "General": {
            "Type": w(ntype),
            "SubType": w(0),
            "NetworkType": w("VIRT" if ntype == "BOX" else "RF"),
            "Parent": w(0 if ntype == "BOX" else 1),
            "Asso": w(0),
            "Name": w(name),
            "Identify": w(0),
        },
    }
    payload.update(extra)
    return payload


def vent(state: str, mode: str = "AUTO", flow: int | None = 33, remain: int = 0, end: int = 0):
    v = {
        "State": w(state),
        "Mode": w(mode),
        "TimeStateRemain": w(remain),
        "TimeStateEnd": w(end),
    }
    if flow is not None:
        v["FlowLvlTgt"] = w(flow)
    return v


class FakeDuco:
    """State + aiohttp app. ``silent=True`` mimics an extract-only box (no temps/bypass)."""

    STATES = ["AUTO", "AUT1", "AUT2", "AUT3", "MAN1", "MAN2", "MAN3", "EMPT"]

    def __init__(self, *, silent: bool = True, with_sensor_node: bool = True) -> None:
        self.silent = silent
        self.writes_remaining = 200
        self.write_log: list[tuple[int, str]] = []
        self.fail_writes_with: int | None = None
        self.nodes: dict[int, dict[str, Any]] = {
            1: node_payload(1, "BOX", "Duco Box", Ventilation=vent("AUTO")),
        }
        if with_sensor_node:
            self.nodes[2] = node_payload(
                2,
                "UCCO2",
                "Vardagsrum",
                Ventilation=vent("AUTO"),
                Sensor={"Co2": w(742), "IaqCo2": w(80), "Temp": w(21.5), "Rh": w(41.0), "IaqRh": w(90)},
            )
        self.app = web.Application()
        r = self.app.router
        r.add_get("/api", self.api)
        r.add_get("/info", self.info)
        r.add_get("/info/nodes", self.info_nodes)
        r.add_get("/info/nodes/{nid}", self.info_node)
        r.add_get("/action/nodes", self.action_nodes)
        r.add_post("/action/nodes/{nid}", self.post_action)
        r.add_get("/config", self.config)
        r.add_get("/config/nodes", self.config_nodes)

    async def api(self, request: web.Request) -> web.Response:
        return web.json_response({"PublicApiVersion": w("2.1"), "ApiInfo": []})

    async def info(self, request: web.Request) -> web.Response:
        q = request.query
        if q.get("module") == "General" and q.get("submodule") == "Board":
            return web.json_response(
                {
                    "General": {
                        "Board": {
                            "BoxName": w("SILENT_CONNECT" if self.silent else "ENERGY"),
                            "BoxSubTypeName": w("Silent" if self.silent else "Energy"),
                            "SerialBoardBox": w("BB1"),
                            "SerialBoardComm": w("BC1"),
                            "SerialDucoBox": w("SN-TEST-1"),
                            "SerialDucoComm": w("DC1"),
                            "Time": w(1700000000),
                            "PublicApiVersion": w("2.1"),
                            "SwVersion": w("2.4.0"),
                        }
                    }
                }
            )
        if q.get("module") == "General" and q.get("submodule") == "PublicApi":
            return web.json_response(
                {"General": {"PublicApi": {"WriteReqCntRemain": w(self.writes_remaining)}}}
            )
        payload: dict[str, Any] = {
            "General": {"Lan": {"RssiWifi": w(-61)}},
            "Diag": {
                "SubSystems": [
                    {"Component": "Ventilation", "Status": "Ok"},
                    {"Component": "Filter", "Status": "Ok"},
                ]
            },
        }
        if not self.silent:
            payload["HeatRecovery"] = {"General": {"TimeFilterRemain": w(120)}}
            payload["Ventilation"] = {
                "Sensor": {"TempOda": w(20), "TempSup": w(190), "TempEta": w(220), "TempEha": w(60)}
            }
        else:
            payload["HeatRecovery"] = {"General": {"TimeFilterRemain": w(9)}}
        return web.json_response(payload)

    async def info_nodes(self, request: web.Request) -> web.Response:
        return web.json_response({"Nodes": list(deepcopy(self.nodes).values())})

    async def info_node(self, request: web.Request) -> web.Response:
        nid = int(request.match_info["nid"])
        return web.json_response(deepcopy(self.nodes[nid]))

    async def action_nodes(self, request: web.Request) -> web.Response:
        nodes = []
        for nid, node in self.nodes.items():
            actions = [
                {"Action": "SetVentilationState", "ValType": "Enum", "Enum": self.STATES},
                {"Action": "SetIdentify", "ValType": "Boolean"},
            ]
            nodes.append({"Node": nid, "Actions": actions})
        return web.json_response({"Nodes": nodes})

    async def post_action(self, request: web.Request) -> web.Response:
        nid = int(request.match_info["nid"])
        body = await request.json()
        if self.fail_writes_with:
            return web.json_response({"Result": "FAILED"}, status=self.fail_writes_with)
        if self.writes_remaining <= 0:
            return web.json_response({"Result": "FAILED"}, status=429)
        self.writes_remaining -= 1
        if body["Action"] == "SetVentilationState":
            state = body["Val"]
            self.write_log.append((nid, state))
            v = self.nodes[nid]["Ventilation"]
            v["State"] = w(state)
            auto = state.startswith("AUT")
            v["Mode"] = w("AUTO" if auto else "MANU")
            idx = state[-1] if state[-1] in "123" else None
            v["FlowLvlTgt"] = w({"1": 33, "2": 66, "3": 100}.get(idx, 33 if auto else 0))
        elif body["Action"] == "SetIdentify":
            self.nodes[nid]["General"]["Identify"] = w(1 if body["Val"] else 0)
        return web.json_response({"Result": "SUCCESS", "Code": 0})

    async def config(self, request: web.Request) -> web.Response:
        # Extract-only boxes have no bypass: the API answers 400 / Code 3.
        return web.json_response({"Code": 3, "Result": "FAILED"}, status=400)

    async def config_nodes(self, request: web.Request) -> web.Response:
        return web.json_response({"Nodes": []})
