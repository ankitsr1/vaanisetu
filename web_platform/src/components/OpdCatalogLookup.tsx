import { useStaleSafeCatalogSearch } from './useStaleSafeCatalogSearch';
import { Search } from 'lucide-react';
import type { MedicineCandidate } from '../lib/opdPrescription';

export function OpdCatalogLookup({ form, line, choose }: {
  form: string; line: number; choose?: (item: MedicineCandidate) => void;
}) {
  const { query, update, items, status } = useStaleSafeCatalogSearch(form);
  return <div className="mt-3"><label className="block text-xs font-semibold">
    <Search size={14} aria-hidden="true" className="mr-1 inline" /> Search by brand or ingredient
    <input aria-label={'Search catalog on line ' + line} className="vs-input mt-1 w-full" maxLength={80}
      value={query} onChange={e => update(e.target.value)} />
    </label><p role="status" className="my-1 text-xs">{status}</p>
    {!choose && <p className="text-xs">Catalog entries are for comparison only. Enter only what is written on the sheet.</p>}
    {items.map(item => choose ? <button type="button" key={[item.brand,item.generic_salt,item.dosage_form].join('|')}
      className="block w-full rounded-lg border border-[var(--border-hairline)] p-2 text-left text-sm"
      onClick={() => choose(item)}><strong>{item.brand}</strong> · {item.dosage_form}
      <span className="block text-xs">{item.generic_salt}</span></button> :
      <p className="my-2 break-words text-sm" key={[item.brand,item.generic_salt,item.dosage_form].join('|')}>
        <strong>{item.brand}</strong> · {item.dosage_form} · {item.generic_salt}</p>)}</div>;
}
