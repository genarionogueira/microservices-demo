'use client'

export function ConnectionIndicator({ 
  status, 
  error 
}: { 
  status: 'connecting' | 'connected' | 'disconnected' | 'error'
  error: string | null
}) {
  const statusConfig = {
    connecting: { color: 'bg-yellow-500', text: 'Connecting...' },
    connected: { color: 'bg-green-500', text: 'Connected' },
    disconnected: { color: 'bg-gray-500', text: 'Disconnected' },
    error: { color: 'bg-red-500', text: 'Error' },
  }
  
  const { color, text } = statusConfig[status]
  
  return (
    <div className="absolute top-4 right-4 z-50 flex items-center gap-2 bg-white px-4 py-2 rounded-lg shadow-lg border">
      <div className={`w-3 h-3 rounded-full ${color} animate-pulse`} />
      <span className="text-sm font-medium">{text}</span>
      {error && (
        <span className="text-xs text-red-600 ml-2" title={error}>
          ⚠️
        </span>
      )}
    </div>
  )
}



