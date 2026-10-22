# HopeFX Mobile App

React Native (Expo) mobile trading app for the HopeFX AI Trading platform.

## Stack

- **Expo SDK 55** — managed workflow
- **React Navigation 7** — stack + bottom tabs
- **Zustand 4** — auth + trading state
- **Axios** — HTTP client with JWT refresh
- **expo-notifications** — push notifications (iOS + Android)
- **expo-secure-store** — encrypted token storage

## Structure

```
mobile-app/
├── App.tsx                    # Root entry — hydration, push init, navigator
├── src/
│   ├── navigation/
│   │   ├── RootNavigator.tsx  # Auth vs Main gate
│   │   ├── AuthNavigator.tsx  # Login, Register, ForgotPassword, 2FA
│   │   ├── MainTabNavigator.tsx
│   │   ├── MoreNavigator.tsx  # More menu and nested AI Assistant route
│   │   └── TradingNavigator.tsx
│   ├── screens/
│   │   ├── auth/              # LoginScreen, RegisterScreen, ForgotPasswordScreen, TwoFactorScreen
│   │   ├── trading/           # TradingScreen, PlaceOrderScreen, OrderDetailScreen, PositionDetailScreen
│   │   ├── settings/          # SettingsScreen
│   │   ├── AssistantChatScreen.tsx # Authenticated, read-only streaming assistant
│   │   ├── DashboardScreen.tsx
│   │   ├── PortfolioScreen.tsx
│   │   └── SignalsScreen.tsx
│   ├── store/
│   │   ├── authStore.ts       # JWT tokens, user profile, SecureStore persistence
│   │   └── tradingStore.ts    # Prices, positions, orders, signals
│   ├── services/
│   │   ├── apiClient.ts       # Axios + single-flight token refresh
│   │   ├── assistantChatStream.ts # Authenticated NDJSON stream client
│   │   ├── authTokenPersistence.ts # Atomic SecureStore rotation
│   │   ├── tokenRefresh.ts    # Single-flight token refresh contract
│   │   ├── wsClient.ts        # WebSocket /ws/live with reconnect
│   │   └── pushNotifications.ts
│   ├── components/            # Button, Card, PriceTag, SignalBadge, ErrorBanner, LoadingSpinner
│   ├── hooks/                 # useLivePrice, useRefreshOnFocus
│   ├── utils/                 # theme.ts, formatters.ts
│   └── types/index.ts
```

## Backend Connection

The app connects to the HopeFX FastAPI backend:

| Feature | Endpoint |
|---------|----------|
| Auth | `POST /api/auth/login` |
| Live prices | `GET /api/trading/price/:symbol` |
| WebSocket | `wss://api.hopefx.io/ws/live` (JWT sent in the first auth message) |
| Place order | `POST /api/trading/order` |
| Signals | `GET /api/signals/latest` |
| Push tokens | `POST /api/mobile/push-token` |
| Notification prefs | `GET/PATCH /api/mobile/notification-prefs` |

## Development

```bash
cd mobile-app
npm install
npx expo start
```

Scan the QR code with Expo Go (iOS/Android) or press `a` for Android emulator.

## Production Build

```bash
npm install -g eas-cli
eas build --platform android --profile production
eas build --platform ios --profile production
```

## Environment

Set `apiBaseUrl` and `wsBaseUrl` in `app.json` under `expo.extra`, or override via EAS build environment variables.

## AI Assistant

The native app exposes the assistant at **More → AI Assistant**. It uses the existing authenticated `POST /api/chat/stream` endpoint and consumes newline-delimited JSON incrementally. The backend remains authoritative for per-user session history, chat quota, provider/model routing, platform grounding, read-only tool authorization, and offline fallback. The mobile client uses the existing single-flight token refresh path once on an expired session; invalid authorization returns the user to the existing sign-in flow.

The UI reports provider/model, grounding, notices, read-only lookup outcomes, and source freshness only when the server supplies them. It does not expose raw tool payloads, and it labels unreported outcomes and freshness instead of inferring success or recency. A request can be stopped; partial output is explicitly marked incomplete and is not presented as a completed answer. A manual resend creates a new chat turn: the prior request may already have reached the server, and the new request may consume another chat quota unit. The visible transcript is held in screen memory, but server-side requests and conversation context follow HOPEFX's account chat-memory policy; the conversation is not device-only.

Generic chat cannot place, modify, close, or cancel trades. Trade execution remains in the existing trading surfaces and their authorization gates. The assistant screen does not implement inbound or outbound phone calls; telephony requires a separate provider, consent, and operational review.
