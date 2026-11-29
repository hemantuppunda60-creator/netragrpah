/**
 * NetraGraph – root application component (M-0 skeleton).
 *
 * In M-1 this will be replaced with the full router, auth guard,
 * query client provider, i18n provider and app shell.
 */
function App() {
  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0f172a 100%)',
        color: '#f1f5f9',
        fontFamily: 'Inter, system-ui, sans-serif',
        gap: '1.5rem',
        textAlign: 'center',
        padding: '2rem',
      }}
    >
      {/* Logo mark */}
      <svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
        <circle cx="32" cy="32" r="30" stroke="#3f63f8" strokeWidth="2" fill="none" />
        <circle cx="32" cy="16" r="5" fill="#3f63f8" />
        <circle cx="16" cy="44" r="5" fill="#3f63f8" />
        <circle cx="48" cy="44" r="5" fill="#3f63f8" />
        <line x1="32" y1="21" x2="16" y2="39" stroke="#3f63f8" strokeWidth="1.5" />
        <line x1="32" y1="21" x2="48" y2="39" stroke="#3f63f8" strokeWidth="1.5" />
        <line x1="21" y1="44" x2="43" y2="44" stroke="#3f63f8" strokeWidth="1.5" />
      </svg>

      <h1 style={{ fontSize: '2rem', fontWeight: 700, margin: 0, letterSpacing: '-0.02em' }}>
        NetraGraph
      </h1>
      <p style={{ color: '#94a3b8', margin: 0, fontSize: '1rem' }}>
        Criminal Network Intelligence Platform — M-0 Skeleton
      </p>
      <div
        style={{
          marginTop: '1rem',
          padding: '1rem 2rem',
          borderRadius: '0.75rem',
          background: 'rgba(63, 99, 248, 0.1)',
          border: '1px solid rgba(63, 99, 248, 0.2)',
          fontSize: '0.875rem',
          color: '#97b5ff',
        }}
      >
        Infrastructure ready · Auth and UI coming in M-1
      </div>
    </div>
  )
}

export default App
