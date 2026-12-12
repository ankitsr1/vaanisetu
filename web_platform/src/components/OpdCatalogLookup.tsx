import { useState, useEffect } from 'react';
import { Search } from 'lucide-react';
import { usePlatform } from '../context/usePlatform';
import type { MedicineCandidate } from '../lib/opdPrescription';

export function OpdCatalogLookup({ form, line, choose }: {
  form: string; line: number; choose: (item: MedicineCandidate) => void;
}) {
  const { api } = usePlatform();
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<MedicineCandidate[]>([]);
  const [status, setStatus] = useState('');
  useEffect(() => {
    const ctrl = new AbortController();
    if (query.trim().length < 2) return;
    const timer = window.setTimeout(async () => {
      try {
        const results = await api.searchOpdCatalog(query.trim(), form, ctrl.signal);
        if (!ctrl.signal.aborted) {
          setItems(results);
          setStatus(results.length ? 'Check the name, form and ingredient before selecting.' : 'No matching entries.');
        }
      } catch {
        if (!ctrl.signal.aborted) setStatus('Search unavailable. You can still edit the line.');
      }
    }, 200);
    return () => { window.clearTimeout(timer); ctrl.abort(); };
  }, [api, form, query]);
  return <div className="mt-3"><label className="block text-xs font-semibold">
    <Search size={14} aria-hidden="true" className="mr-1 inline" /> Search by brand or ingredient
    <input aria-label={'Search catalog on line ' + line} className="vs-input mt-1 w-full" maxLength={80}
      value={query} onChange={e => { setQuery(e.target.value); setItems([]); setStatus(''); }} />
    </label><p role="status" className="my-1 text-xs">{status}</p>
    {items.map(item => <button key={[item.brand,item.generic_salt,item.dosage_form].join('|')}
      className="block w-full rounded-lg border border-[var(--border-hairline)] p-2 text-left text-sm"
      onClick={() => choose(item)}><strong>{item.brand}</strong> · {item.dosage_form}
      <span className="block text-xs">{item.generic_salt}</span></button>)}</div>;
}
