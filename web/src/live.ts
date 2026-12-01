/** Canlı veri akışı: WebSocket bağlantısı, otomatik yeniden bağlanma. */

import { useEffect, useRef, useState } from "react";
import type { Alarm, Gateway, LiveState } from "./api";

export type ConnectionState = "connecting" | "online" | "offline";

export interface LiveFeed {
  liveByCode: Record<string, LiveState>;
  alarms: Alarm[];
  gateways: Record<string, Gateway>;
  connection: ConnectionState;
  lastEventAt: number | null;
  events: number;
  alarmEvents: number;
}

interface SnapshotMessage {
  type: "snapshot";
  furnaces: { code: string; live: LiveState }[];
  alarms: Alarm[];
}

interface TelemetryMessage {
  type: "telemetry";
  furnace: { code: string; live: LiveState };
}

interface AlarmEventMessage {
  type: "alarm_opened" | "alarm_closed";
  furnace: { id: number; code: string; name?: string } | null;
  alarms: { id: number; code: string; severity?: string; message?: string; started_at?: string }[];
}

interface GatewayMessage {
  type: "gateway";
  gateway: Gateway;
}

export function useLive(token: string | null): LiveFeed {
  const [liveByCode, setLiveByCode] = useState<Record<string, LiveState>>({});
  const [alarms, setAlarms] = useState<Alarm[]>([]);
  const [gateways, setGateways] = useState<Record<string, Gateway>>({});
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const [lastEventAt, setLastEventAt] = useState<number | null>(null);
  const [events, setEvents] = useState(0);
  const [alarmEvents, setAlarmEvents] = useState(0);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!token) return;
    let stopped = false;
    let attempt = 0;
    let reconnectTimer: number | undefined;
    let pingTimer: number | undefined;

    const connect = () => {
      if (stopped) return;
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${protocol}//${window.location.host}/ws/live?token=${encodeURIComponent(token)}`;
      const socket = new WebSocket(url);
      socketRef.current = socket;
      setConnection((current) => (current === "online" ? current : "connecting"));

      socket.onopen = () => {
        attempt = 0;
        setConnection("online");
        pingTimer = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send("ping");
        }, 25000);
      };

      socket.onmessage = (event) => {
        let message: unknown;
        try {
          message = JSON.parse(event.data as string);
        } catch {
          return;
        }
        const payload = message as { type?: string };
        if (!payload.type) return;
        setLastEventAt(Date.now());
        setEvents((value) => value + 1);

        if (payload.type === "snapshot") {
          const snapshot = message as SnapshotMessage;
          const next: Record<string, LiveState> = {};
          for (const furnace of snapshot.furnaces ?? []) next[furnace.code] = furnace.live;
          setLiveByCode(next);
          setAlarms(snapshot.alarms ?? []);
          return;
        }

        if (payload.type === "telemetry") {
          const telemetry = message as TelemetryMessage;
          const furnace = telemetry.furnace;
          if (!furnace?.code) return;
          setLiveByCode((current) => ({ ...current, [furnace.code]: furnace.live }));
          return;
        }

        if (payload.type === "alarm_opened") {
          setAlarmEvents((value) => value + 1);
          const alarmMessage = message as AlarmEventMessage;
          const fresh: Alarm[] = (alarmMessage.alarms ?? []).map((alarm) => ({
            id: alarm.id,
            code: alarm.code,
            severity: (alarm.severity as Alarm["severity"]) ?? "warning",
            message: alarm.message ?? alarm.code,
            started_at: alarm.started_at ?? new Date().toISOString(),
            ended_at: null,
            is_open: true,
            acknowledged_at: null,
            acknowledged_by: null,
            furnace: alarmMessage.furnace
              ? {
                  id: alarmMessage.furnace.id,
                  code: alarmMessage.furnace.code,
                  name: alarmMessage.furnace.name ?? alarmMessage.furnace.code,
                }
              : null,
          }));
          setAlarms((current) => [...fresh, ...current]);
          return;
        }

        if (payload.type === "alarm_closed") {
          setAlarmEvents((value) => value + 1);
          const alarmMessage = message as AlarmEventMessage;
          const closedIds = new Set((alarmMessage.alarms ?? []).map((a) => a.id));
          setAlarms((current) =>
            current.map((alarm) =>
              closedIds.has(alarm.id)
                ? { ...alarm, is_open: false, ended_at: new Date().toISOString() }
                : alarm,
            ),
          );
          return;
        }

        if (payload.type === "gateway") {
          const gatewayMessage = message as GatewayMessage;
          if (gatewayMessage.gateway?.gateway_id) {
            setGateways((current) => ({
              ...current,
              [gatewayMessage.gateway.gateway_id]: gatewayMessage.gateway,
            }));
          }
        }
      };

      const scheduleReconnect = () => {
        if (stopped) return;
        setConnection("offline");
        attempt += 1;
        const delay = Math.min(1000 * 2 ** (attempt - 1), 15000);
        reconnectTimer = window.setTimeout(connect, delay);
      };

      socket.onclose = () => {
        window.clearInterval(pingTimer);
        scheduleReconnect();
      };
      socket.onerror = () => {
        socket.close();
      };
    };

    connect();
    return () => {
      stopped = true;
      window.clearTimeout(reconnectTimer);
      window.clearInterval(pingTimer);
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [token]);

  return { liveByCode, alarms, gateways, connection, lastEventAt, events, alarmEvents };
}
