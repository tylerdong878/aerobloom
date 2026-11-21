"use client";

import { ChevronDownIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

import type { Row, TimeFormat } from "./history";

const number = (value: number | null, digits: number) =>
  value === null ? "–" : value.toLocaleString([], { minimumFractionDigits: digits, maximumFractionDigits: digits });

const spread = (low: number | null, high: number | null, digits: number) =>
  low === null || high === null ? "" : ` (${number(low, digits)} to ${number(high, digits)})`;

/** Every value the charts show, newest first, for reading exact numbers or without a mouse. */
export function HistoryTable({ rows, time }: { rows: Row[]; time: TimeFormat }) {
  const withReadings = rows.filter((row) => row.readings > 0).reverse();

  return (
    <Collapsible>
      <CollapsibleTrigger render={<Button variant="outline" size="sm" className="group" />}>
        Show as a table
        <ChevronDownIcon className="transition-transform group-data-panel-open:rotate-180" />
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-3 max-h-96 overflow-auto rounded-lg border">
        <Table>
          <TableHeader className="sticky top-0 bg-background">
            <TableRow>
              <TableHead>Time</TableHead>
              <TableHead className="text-right">Readings</TableHead>
              <TableHead className="text-right">Temperature °C (low to high)</TableHead>
              <TableHead className="text-right">Humidity % (low to high)</TableHead>
              <TableHead className="text-right">Pressure hPa</TableHead>
              <TableHead className="text-right">Clear light</TableHead>
              <TableHead className="text-right">NIR</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody className="tabular-nums">
            {withReadings.map((row) => (
              <TableRow key={row.t}>
                <TableCell>{time.stretch(row.t)}</TableCell>
                <TableCell className="text-right">{row.readings}</TableCell>
                <TableCell className="text-right">
                  {number(row.temperature_c, 1)}
                  {spread(row.temperature_min_c, row.temperature_max_c, 1)}
                </TableCell>
                <TableCell className="text-right">
                  {number(row.humidity_percent, 0)}
                  {spread(row.humidity_min_percent, row.humidity_max_percent, 0)}
                </TableCell>
                <TableCell className="text-right">{number(row.pressure_hpa, 1)}</TableCell>
                <TableCell className="text-right">{number(row.light_clear, 0)}</TableCell>
                <TableCell className="text-right">{number(row.light_nir, 0)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CollapsibleContent>
    </Collapsible>
  );
}
