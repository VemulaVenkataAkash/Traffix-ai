'use client';

import React, { useEffect, useRef } from 'react';
import 'leaflet/dist/leaflet.css';
import type { IntersectionItem } from '@/lib/types';

const LEVEL_HEX: Record<string, string> = {
  LOW: '#10b981',
  MODERATE: '#f59e0b',
  HIGH: '#f97316',
  SEVERE: '#ef4444',
};

export default function IntersectionMap({
  intersections,
  selectedId,
  onSelect,
  height = '380px',
}: {
  intersections: IntersectionItem[];
  selectedId?: number | null;
  onSelect?: (id: number) => void;
  height?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<any>(null);
  const markersRef = useRef<any[]>([]);

  useEffect(() => {
    let cancelled = false;

    (async () => {
      const L = (await import('leaflet')).default;
      if (cancelled || !containerRef.current) return;

      if (!mapRef.current) {
        const center: [number, number] = intersections.length
          ? [intersections[0].latitude, intersections[0].longitude]
          : [12.9716, 77.5946];
        mapRef.current = L.map(containerRef.current, {
          center,
          zoom: 12,
          scrollWheelZoom: true,
        });
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
          attribution: '&copy; OpenStreetMap contributors',
          maxZoom: 18,
        }).addTo(mapRef.current);
      }

      const map = mapRef.current;
      markersRef.current.forEach((m) => map.removeLayer(m));
      markersRef.current = [];

      const bounds: [number, number][] = [];
      intersections.forEach((inter) => {
        const color = LEVEL_HEX[inter.congestion_level] || '#38bdf8';
        const isSelected = selectedId === inter.id;
        bounds.push([inter.latitude, inter.longitude]);

        const marker = L.circleMarker([inter.latitude, inter.longitude], {
          radius: isSelected ? 13 : 9,
          fillColor: color,
          color: isSelected ? '#ffffff' : '#0f172a',
          weight: isSelected ? 3 : 2,
          opacity: 1,
          fillOpacity: 0.9,
        }).addTo(map);

        marker.bindTooltip(
          `<div style="font-size:12px;line-height:1.4">
            <strong>${inter.name}</strong><br/>
            Level: <span style="color:${color};font-weight:600">${inter.congestion_level}</span> (${inter.avg_congestion_score}/100)<br/>
            Vehicles: ${inter.total_vehicles} | Signal: ${inter.controller?.active_road_direction ?? '-'} ${inter.controller?.signal_color ?? ''}
          </div>`,
          { direction: 'top', offset: [0, -8] }
        );
        marker.on('click', () => onSelect?.(inter.id));
        markersRef.current.push(marker);
      });

      if (bounds.length > 1 && !selectedId) {
        map.fitBounds(bounds, { padding: [36, 36], maxZoom: 13 });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [intersections, selectedId, onSelect]);

  useEffect(() => {
    return () => {
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
  }, []);

  return (
    <div
      ref={containerRef}
      style={{ height }}
      className="w-full overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)]"
    />
  );
}
