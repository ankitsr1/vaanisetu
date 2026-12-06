export function computeMonthlyCosts(minutes: number) {
  const sarvam = Math.round(minutes * 3.5);
  const bolna = Math.round(minutes * 5.52);
  const vaani =
    minutes <= 5000
      ? 2999
      : minutes <= 30000
        ? 14999
        : Math.round(14999 + (minutes - 30000) * 0.25);
  return {
    sarvam,
    bolna,
    vaani,
    savedMin: Math.max(0, sarvam - vaani),
    savedMax: Math.max(0, bolna - vaani),
  };
}
