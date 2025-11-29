# Microservices Visualizer UI

A Next.js application that visualizes microservices architecture using React Flow, showing services and animated deal flows between them.

## Features

- **Visual Service Representation**: Each microservice is displayed as a styled node
- **Animated Data Flow**: SVG animations show deals flowing between services
- **Interactive Canvas**: Pan, zoom, and explore the architecture
- **Real-time Status**: Service status indicators (running, stopped, error)
- **Modern UI**: Built with shadcn/ui components and Tailwind CSS

## Tech Stack

- **Next.js 14+** with App Router
- **TypeScript** for type safety
- **React Flow** for interactive diagrams
- **shadcn/ui** for UI components
- **Tailwind CSS** for styling

## Development

### Prerequisites

- Node.js 20+
- npm or yarn

### Local Development

```bash
# Install dependencies
npm install

# Run development server
npm run dev

# Open http://localhost:3000
```

### Docker Development

```bash
# From project root
docker-compose up ui

# Or build and run all services
docker-compose up
```

## Project Structure

```
ui/
├── src/
│   ├── app/
│   │   ├── page.tsx          # Main visualization page
│   │   └── layout.tsx        # Root layout
│   ├── components/
│   │   ├── ui/               # shadcn components
│   │   └── flow/
│   │       ├── ServiceNode.tsx    # Custom service node
│   │       └── AnimatedEdge.tsx   # Animated edge component
│   ├── types/
│   │   └── flow.ts           # TypeScript types
│   └── lib/
│       └── utils.ts          # Utilities
├── Dockerfile                # Multi-stage production build
└── next.config.ts           # Next.js configuration
```

## Customization

### Adding New Services

Edit `src/app/page.tsx`:

```typescript
const initialNodes: ServiceNodeType[] = [
  {
    id: 'new-service',
    type: 'service',
    position: { x: 300, y: 300 },
    data: {
      name: 'new_service',
      status: 'running',
    },
  },
  // ... other nodes
];
```

### Customizing Animations

Edit animation properties in edges:

```typescript
const initialEdges: AnimatedEdgeType[] = [
  {
    id: 'edge-id',
    source: 'source-id',
    target: 'target-id',
    type: 'animated',
    data: {
      animationSpeed: 2,        // seconds
      animationColor: '#10b981', // hex color
    },
  },
];
```

## Future Enhancements

- Connect to backend GraphQL gateway
- Real-time data updates via WebSocket
- Interactive service details panel
- Service health monitoring
- Export diagrams as PNG/SVG
- Multiple animation speeds and styles

## Production Build

```bash
# Build for production
npm run build

# Start production server
npm start
```

## Docker Production

The Dockerfile uses multi-stage builds for optimized production images:

1. **deps**: Install dependencies
2. **builder**: Build Next.js application
3. **runner**: Minimal production runtime

```bash
docker build -t microservices-ui .
docker run -p 3000:3000 microservices-ui
```
