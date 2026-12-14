export type SheetDemo = 'OPD pad' | 'Negative emergency card';

export async function makeDemoSheet(kind: SheetDemo): Promise<File> {
  const negative = kind === 'Negative emergency card';
  const canvas = document.createElement('canvas');
  canvas.width = 840;
  canvas.height = 1050;
  const ink = canvas.getContext('2d');
  if (!ink) throw new Error('Unable to draw the example sheet.');
  ink.fillStyle = negative ? '#292929' : '#fffdf5';
  ink.fillRect(0, 0, canvas.width, canvas.height);
  ink.fillStyle = negative ? '#eee' : '#183444';
  ink.font = 'bold 38px Georgia, serif';
  ink.fillText(kind, 56, 100);
  ink.font = '25px sans-serif';
  ink.fillText('Fictional training sheet', 56, 158);
  ink.fillRect(56, 190, 725, 2);
  ink.font = 'italic 38px Georgia, serif';
  const lines = negative ? ['Rx', 'Drug: Example A', 'Dose: [unreadable]'] :
    ['Rx', 'Tab Example A     1 — 1', 'Tab Example B     [unreadable]'];
  lines.forEach((line, i) => ink.fillText(line, 65, 295 + i * 112));
  const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob(value =>
    value ? resolve(value) : reject(new Error('Unable to generate the example.')), 'image/png'));
  return new File([blob], kind + '.png', { type: 'image/png' });
}
