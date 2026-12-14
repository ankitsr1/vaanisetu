import { useEffect, useRef, useState } from 'react';
import { usePlatform } from '../context/usePlatform';
import type { MedicineCandidate } from '../lib/opdPrescription';

export function useStaleSafeCatalogSearch(form: string) {
  const { api } = usePlatform();
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<MedicineCandidate[]>([]);
  const [status, setStatus] = useState('');
  const sequence = useRef(0);
  const update = (value: string) => {
    sequence.current++;
    setQuery(value);
    setItems([]);
    setStatus('');
  };
  useEffect(() => {
    const id = ++sequence.current;
    const ctrl = new AbortController();
    if (query.trim().length < 2) return;
    const timer = window.setTimeout(async () => {
      try {
        const results = await api.searchOpdCatalog(query.trim(), form, ctrl.signal);
        if (!ctrl.signal.aborted && id === sequence.current) {
          setItems(results);
          setStatus(results.length ? 'Check the name, form and ingredient before selecting.' : 'No matching entries.');
        }
      } catch {
        if (!ctrl.signal.aborted && id === sequence.current) {
          setItems([]);
          setStatus('Search unavailable. You can still edit the line.');
        }
      }
    }, 200);
    return () => { window.clearTimeout(timer); ctrl.abort(); };
  }, [api, form, query]);
  return { query, update, items, status };
}
