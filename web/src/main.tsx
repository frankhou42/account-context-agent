import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { AccountView } from './AccountView'
import { useLoad, type Summary, type Unlinked } from './api'
import { day } from './format'
import './style.css'

const fromHash = () => decodeURIComponent(location.hash.slice(1))

function App() {
  const { data, error, load } = useLoad<Summary[]>('/api/accounts', 5000)
  const [id, setId] = useState(fromHash)
  const [by, setBy] = useState(() => localStorage.getItem('reviewer') ?? '')

  useEffect(() => {
    const follow = () => setId(fromHash())
    addEventListener('hashchange', follow)
    return () => removeEventListener('hashchange', follow)
  }, [])

  return (
    <>
      <header>
        <h1>Account briefs</h1>
        <label>
          Your name{' '}
          <input
            value={by}
            maxLength={80}
            onChange={(e) => {
              setBy(e.target.value)
              localStorage.setItem('reviewer', e.target.value)
            }}
          />
        </label>
      </header>
      <div className="columns">
        <nav aria-label="Accounts">
          {error && <p role="alert">{error}</p>}
          <ul>
            {data?.map((a) => (
              <li key={a.id}>
                <a href={`#${encodeURIComponent(a.id)}`} aria-current={a.id === id || undefined}>
                  {a.name}
                  <small>
                    {a.pending ? `${a.pending} to decide` : a.brief ? 'Nothing to decide' : 'No brief yet'}
                  </small>
                </a>
              </li>
            ))}
            <li>
              <a href="#unlinked" aria-current={id === 'unlinked' || undefined}>
                Messages without an account
              </a>
            </li>
          </ul>
        </nav>
        <main>
          {id === 'unlinked' ? (
            <UnlinkedView />
          ) : id ? (
            <AccountView key={id} id={id} by={by} onChange={load} />
          ) : (
            <p>Choose an account. Those with updates to decide are at the top.</p>
          )}
        </main>
      </div>
    </>
  )
}

function UnlinkedView() {
  const { data, error } = useLoad<Unlinked[]>('/api/unlinked', 10_000)
  return (
    <>
      <h2>Messages without an account</h2>
      <p>These could be about more than one company, so no brief uses them.</p>
      {error && <p role="alert">{error}</p>}
      {data?.length === 0 && <p>There are none.</p>}
      <ul className="plain">
        {data?.map((m) => (
          <li key={m.id}>
            <p>{m.text}</p>
            <small className="quiet">
              {m.id}, {day(m.date)}, filed under “{m.hint}”: {m.link_reason}
            </small>
          </li>
        ))}
      </ul>
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
