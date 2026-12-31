// How well the AI explorer does on its own. The numbers are written by benchmarks/ai_benchmark.py;
// the file holds `null` until enough runs are finished.
import data from "./ai-benchmark.json";

export type AiBenchmark = {
  model: string;
  maxSteps: number;
  bugRuns: number;
  cleanRuns: number;
  planted: number;
  foundMean: number;
  foundMin: number;
  foundMax: number;
  foundInAnyRun: number;
  precision: number;
  falseAlarms: number;
  costPerRunUsd: number;
  updated: string;
};

export const aiBenchmark = data as AiBenchmark | null;
