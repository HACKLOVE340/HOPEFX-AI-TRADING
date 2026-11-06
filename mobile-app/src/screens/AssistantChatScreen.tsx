// HOPEFX-AI-TRADING — AGPL-3.0
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AppState,
  AccessibilityInfo,
  ActivityIndicator,
  FlatList,
  KeyboardAvoidingView,
  NativeScrollEvent,
  NativeSyntheticEvent,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useFocusEffect, useNavigation } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import { apiClient } from '../services/apiClient';
import {
  AssistantChatDoneEvent,
  AssistantChatStreamError,
  AssistantChatStreamHandle,
  AssistantChatStreamEvent,
} from '../services/assistantChatStream';
import { useAuthStore } from '../store/authStore';
import { COLORS, RADIUS, SPACING, TEXT } from '../utils/theme';
import { normalizeToolEvidence, type ToolEvidence } from './assistantChatPresentation';

type AssistantNavigation = NativeStackNavigationProp<{ AssistantChat: undefined }>;
type MessageStatus = 'streaming' | 'complete' | 'interrupted' | 'error';

interface AssistantMetadata {
  provider?: string | null;
  model?: string | null;
  mode?: string;
  grounded?: boolean;
  notice?: string | null;
  tools: ToolEvidence[];
  omittedTools: number;
}

interface ConversationMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  status?: MessageStatus;
  metadata?: AssistantMetadata;
  retryPrompt?: string;
  errorMessage?: string;
}

let messageSequence = 0;
const MAX_VISIBLE_MESSAGES = 100;

function createId(prefix: string): string {
  messageSequence += 1;
  return `${prefix}-${Date.now().toString(36)}-${messageSequence.toString(36)}`;
}

function createSessionId(): string {
  return `mobile-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function metadataFromDone(event: AssistantChatDoneEvent): AssistantMetadata {
  const evidence = normalizeToolEvidence(event.tools);
  return {
    provider: event.provider,
    model: event.model,
    mode: event.mode,
    grounded: event.grounded,
    notice: event.notice,
    tools: evidence.tools,
    omittedTools: evidence.omitted,
  };
}

function providerLabel(metadata: AssistantMetadata): string {
  if (metadata.mode === 'offline') return 'Platform reference · no model answered';
  const model = [metadata.provider, metadata.model].filter(Boolean).join(' · ');
  if (model) return model;
  if (metadata.mode === 'model') return 'Model response · provider not reported';
  return 'Assistant response';
}

const QUICK_PROMPTS = [
  'Summarize my current risk status',
  'Check platform service health',
  'Review recent XAUUSD chart context',
];

export function AssistantChatScreen() {
  const navigation = useNavigation<AssistantNavigation>();
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [validationMessage, setValidationMessage] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [isNearBottom, setIsNearBottom] = useState(true);
  const [hasNewerContent, setHasNewerContent] = useState(false);
  const listRef = useRef<FlatList<ConversationMessage>>(null);
  const inputRef = useRef<TextInput>(null);
  const activeStream = useRef<AssistantChatStreamHandle | null>(null);
  const mounted = useRef(true);
  const nearBottomRef = useRef(true);
  const lastAnnouncement = useRef('');
  const sessionId = useRef<string | null>(null);
  if (!sessionId.current) sessionId.current = createSessionId();

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      activeStream.current?.cancel();
    };
  }, []);

  useFocusEffect(useCallback(() => {
    return () => activeStream.current?.cancel();
  }, []));

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      if (state !== 'active') activeStream.current?.cancel();
    });
    return () => subscription.remove();
  }, []);

  useEffect(() => {
    if (validationMessage) AccessibilityInfo.announceForAccessibility(validationMessage);
  }, [validationMessage]);

  useEffect(() => {
    const lastAssistant = [...messages].reverse().find((message) => message.role === 'assistant');
    if (!lastAssistant) return;
    let state = lastAssistant.status ?? 'idle';
    let announcement = '';
    if (isSending && lastAssistant.status === 'streaming') {
      state = 'streaming';
      announcement = 'Assistant is responding.';
    } else if (lastAssistant.status === 'complete') {
      announcement = 'Assistant response complete.';
    } else if (lastAssistant.status === 'interrupted') {
      announcement = 'Assistant response stopped. The partial text is incomplete.';
    } else if (lastAssistant.status === 'error') {
      announcement = lastAssistant.errorMessage ?? 'Assistant response failed.';
    }
    const key = `${lastAssistant.id}:${state}`;
    if (announcement && lastAnnouncement.current !== key) {
      lastAnnouncement.current = key;
      AccessibilityInfo.announceForAccessibility(announcement);
    }
  }, [isSending, messages]);

  const updateAssistant = useCallback((assistantId: string, update: (message: ConversationMessage) => ConversationMessage) => {
    if (!mounted.current) return;
    setMessages((current) => current.map((message) =>
      message.id === assistantId ? update(message) : message
    ));
  }, []);

  const sendMessage = useCallback(async (rawText?: string) => {
    const text = (rawText ?? draft).trim();
    if (!text) {
      setValidationMessage('Type a question before sending.');
      return;
    }
    if (text.length > 4096) {
      setValidationMessage('Messages must be 4,096 characters or fewer.');
      return;
    }
    if (activeStream.current) return;

    setValidationMessage(null);
    setDraft('');
    const assistantId = createId('assistant');
    setMessages((current) => [
      ...current,
      { id: createId('user'), role: 'user' as const, text },
      { id: assistantId, role: 'assistant' as const, text: '', status: 'streaming' as const, retryPrompt: text },
    ].slice(-MAX_VISIBLE_MESSAGES));

    setIsSending(true);
    let handle: AssistantChatStreamHandle;
    try {
      handle = apiClient.streamAssistantChat(text, sessionId.current!, (event: AssistantChatStreamEvent) => {
        if (event.type === 'delta') {
          updateAssistant(assistantId, (message) => ({
            ...message,
            text: message.text + event.text,
            status: 'streaming',
          }));
        } else if (event.type === 'done') {
          updateAssistant(assistantId, (message) => ({
            ...message,
            text: message.text || event.response,
            metadata: metadataFromDone(event),
          }));
        }
      });
    } catch (error) {
      const streamError = error instanceof AssistantChatStreamError
        ? error
        : new AssistantChatStreamError('Assistant request could not be started. Retry when ready.');
      updateAssistant(assistantId, (message) => ({
        ...message,
        status: 'error',
        errorMessage: streamError.message,
        retryPrompt: text,
      }));
      if (mounted.current) setIsSending(false);
      return;
    }
    activeStream.current = handle;

    try {
      const done = await handle.promise;
      updateAssistant(assistantId, (message) => ({
        ...message,
        text: done.response || message.text,
        status: 'complete',
        metadata: metadataFromDone(done),
        errorMessage: undefined,
      }));
    } catch (error) {
      const streamError = error instanceof AssistantChatStreamError
        ? error
        : new AssistantChatStreamError('Assistant request failed. Retry when ready.');
      updateAssistant(assistantId, (message) => ({
        ...message,
        text: streamError.partialText,
        status: streamError.cancelled ? 'interrupted' : 'error',
        errorMessage: streamError.message,
        retryPrompt: text,
      }));
      if (streamError.unauthorized) {
        void useAuthStore.getState().logout().catch(() => undefined);
      }
    } finally {
      if (activeStream.current === handle) activeStream.current = null;
      if (mounted.current) setIsSending(false);
    }
  }, [draft, updateAssistant]);

  const handleListScroll = useCallback((event: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentOffset, contentSize, layoutMeasurement } = event.nativeEvent;
    const nearBottom = layoutMeasurement.height + contentOffset.y >= contentSize.height - 96;
    if (nearBottom !== nearBottomRef.current) {
      nearBottomRef.current = nearBottom;
      setIsNearBottom(nearBottom);
    }
    if (nearBottom) setHasNewerContent(false);
  }, []);

  const handleContentSizeChange = useCallback(() => {
    if (nearBottomRef.current) {
      listRef.current?.scrollToEnd({ animated: true });
      setHasNewerContent(false);
    } else {
      setHasNewerContent(true);
    }
  }, []);

  const scrollToLatest = useCallback(() => {
    nearBottomRef.current = true;
    setIsNearBottom(true);
    setHasNewerContent(false);
    listRef.current?.scrollToEnd({ animated: true });
  }, []);

  const stopResponse = useCallback(() => {
    activeStream.current?.cancel();
  }, []);

  const renderMessage = useCallback(({ item }: { item: ConversationMessage }) => {
    if (item.role === 'user') {
      return (
        <View style={styles.userRow}>
          <View style={styles.userBubble}>
          <Text style={styles.userText}>{item.text}</Text>
          </View>
        </View>
      );
    }

    const meta = item.metadata;
    return (
      <View style={styles.assistantRow}>
        <View style={styles.assistantMark}>
          <Ionicons name="sparkles" size={15} color={COLORS.accent} />
        </View>
        <View style={styles.assistantColumn}>
          <View style={styles.assistantBubble}>
            {item.text ? (
              <Text style={styles.assistantText}>{item.text}</Text>
            ) : item.status === 'streaming' ? (
              <View style={styles.thinkingRow}>
                <ActivityIndicator size="small" color={COLORS.accent} />
                <Text style={styles.thinkingText}>Preparing a grounded response…</Text>
              </View>
            ) : null}

            {item.status === 'streaming' && item.text.length > 0 && (
              <View style={styles.streamingCaption}>
                <ActivityIndicator size="small" color={COLORS.accent} />
                <Text style={styles.captionText}>Response in progress</Text>
              </View>
            )}

            {item.status === 'interrupted' && (
              <View style={styles.stateNotice}>
                <Ionicons name="pause-circle-outline" size={16} color={COLORS.warning} />
                <Text style={styles.warningText}>Stopped. This partial response is incomplete.</Text>
              </View>
            )}

            {item.status === 'error' && item.errorMessage && (
              <View style={styles.stateNotice}>
                <Ionicons name="alert-circle-outline" size={16} color={COLORS.warning} />
                <Text style={styles.warningText}>{item.errorMessage}</Text>
              </View>
            )}

            {meta && (
              <View style={styles.metadataBlock}>
                <View style={styles.metadataHeading}>
                  <Text style={styles.sourceTitle}>{providerLabel(meta)}</Text>
                  <Text style={styles.groundedLabel}>
                    {meta.grounded === true
                      ? 'PLATFORM CONTEXT INCLUDED'
                      : meta.grounded === false ? 'NOT GROUNDED' : 'GROUNDING NOT REPORTED'}
                  </Text>
                </View>
                {meta.notice ? (
                  <View style={styles.noticeBox}>
                    <Ionicons name="information-circle-outline" size={15} color={COLORS.info} />
                    <Text style={styles.noticeText}>{meta.notice}</Text>
                  </View>
                ) : null}
                {(meta.tools.length > 0 || meta.omittedTools > 0) && (
                  <View style={styles.evidenceBlock}>
                    <Text style={styles.evidenceTitle}>Read-only lookups</Text>
                    {meta.tools.map((tool, index) => (
                      <View key={`${tool.name}-${index}`} style={styles.evidenceRow}>
                        <View style={[styles.evidenceDot, { backgroundColor: tool.succeeded === true ? COLORS.success : tool.succeeded === false ? COLORS.warning : COLORS.textMuted }]} />
                        <View style={styles.evidenceCopy}>
                          <Text style={styles.evidenceName}>{tool.name}</Text>
                          <Text style={styles.evidenceFreshness}>{tool.freshness}</Text>
                        </View>
                        <Text style={[styles.evidenceStatus, { color: tool.succeeded === true ? COLORS.success : tool.succeeded === false ? COLORS.warning : COLORS.textMuted }]}>
                          {tool.succeeded === true ? 'OK' : tool.succeeded === false ? 'UNAVAILABLE' : 'NOT REPORTED'}
                        </Text>
                      </View>
                    ))}
                    {meta.omittedTools > 0 ? (
                      <Text style={styles.evidenceOmitted}>
                        Showing {meta.tools.length} of {meta.tools.length + meta.omittedTools} reported lookups.
                      </Text>
                    ) : null}
                  </View>
                )}
              </View>
            )}

            {(item.status === 'interrupted' || item.status === 'error') && item.retryPrompt && (
              <View>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Send this question again as a new request"
                  accessibilityHint="The earlier request may have reached the server. Sending again creates a new chat turn and may use another chat quota unit. It does not place or change a trade."
                  testID={`assistant-retry-${item.id}`}
                  onPress={() => void sendMessage(item.retryPrompt)}
                  style={styles.retryButton}
                >
                  <Ionicons name="refresh" size={15} color={COLORS.accent} />
                  <Text style={styles.retryText}>Send again as new request</Text>
                </Pressable>
                <Text style={styles.retryNotice}>
                  The previous request may have processed. Sending again creates a new turn and may use quota.
                </Text>
              </View>
            )}
          </View>
        </View>
      </View>
    );
  }, [sendMessage]);

  const renderEmptyState = useCallback(() => (
    <View style={styles.emptyState}>
      <View style={styles.heroMark}>
        <Ionicons name="sparkles" size={24} color={COLORS.accent} />
      </View>
      <Text style={styles.emptyTitle}>Your HOPEFX assistant</Text>
      <Text style={styles.emptyBody}>
        Ask about your own risk, platform health, or market context. Replies may use the configured model or the platform reference.
      </Text>
      <View style={styles.capabilityNote}>
        <Ionicons name="eye-outline" size={16} color={COLORS.accent} />
        <Text style={styles.capabilityText}>Read-only in chat. It cannot place, change, or close trades.</Text>
      </View>
      <Text style={styles.quickTitle}>TRY A QUESTION</Text>
      <View style={styles.quickPrompts}>
        {QUICK_PROMPTS.map((prompt) => (
          <Pressable
            key={prompt}
            accessibilityRole="button"
            accessibilityLabel={prompt}
            onPress={() => void sendMessage(prompt)}
            style={styles.quickPrompt}
          >
            <Text style={styles.quickPromptText}>{prompt}</Text>
            <Ionicons name="arrow-up" size={14} color={COLORS.accent} />
          </Pressable>
        ))}
      </View>
      <Text style={styles.localPrivacyNote}>The transcript is held in this screen; HOPEFX servers may retain conversation context under your account policy.</Text>
    </View>
  ), [sendMessage]);

  const sendEmpty = !draft.trim();

  return (
    <SafeAreaView style={styles.safeArea} edges={['top', 'bottom']}>
      <KeyboardAvoidingView
        style={styles.container}
        behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
        keyboardVerticalOffset={Platform.OS === 'ios' ? 8 : 0}
      >
        <View style={styles.header}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Back to More"
            onPress={() => navigation.goBack()}
            style={styles.backButton}
          >
            <Ionicons name="chevron-back" size={22} color={COLORS.text} />
          </Pressable>
          <View style={styles.headerCopy}>
            <Text style={styles.headerTitle}>AI Assistant</Text>
            <Text style={styles.headerSubtitle}>Your account · grounded answers</Text>
          </View>
          <View style={styles.readOnlyChip}>
            <Ionicons name="eye-outline" size={12} color={COLORS.accent} />
            <Text style={styles.readOnlyText}>READ-ONLY</Text>
          </View>
        </View>

        <View style={styles.securityNote}>
          <Ionicons name="shield-checkmark-outline" size={16} color={COLORS.accent} />
          <Text style={styles.securityText}>Lookups use your signed-in permissions; chat cannot trade. HOPEFX servers may retain conversation context under your account policy.</Text>
        </View>

        <FlatList
          ref={listRef}
          data={messages}
          keyExtractor={(item) => item.id}
          renderItem={renderMessage}
          ListEmptyComponent={renderEmptyState}
          ListHeaderComponent={messages.length >= MAX_VISIBLE_MESSAGES ? (
            <Text style={styles.historyNotice}>Only the most recent {MAX_VISIBLE_MESSAGES} messages are shown to keep this screen responsive. Server-side chat context is separate.</Text>
          ) : null}
          contentContainerStyle={[styles.messageList, messages.length === 0 && styles.emptyList]}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={handleContentSizeChange}
          onScroll={handleListScroll}
          scrollEventThrottle={16}
          showsVerticalScrollIndicator={false}
        />

        {!isNearBottom && hasNewerContent ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Jump to latest assistant response"
            onPress={scrollToLatest}
            style={styles.latestButton}
          >
            <Text style={styles.latestButtonText}>Jump to latest response</Text>
          </Pressable>
        ) : null}

        <View style={styles.composerWrap}>
          {validationMessage ? <Text accessibilityLiveRegion="assertive" style={styles.validationText}>{validationMessage}</Text> : null}
          <View style={styles.composer}>
            <TextInput
              ref={inputRef}
              value={draft}
              onChangeText={(value) => {
                setDraft(value);
                if (value.length >= 4096) {
                  setValidationMessage('Maximum length reached. Shorten this message to send it.');
                } else if (validationMessage) {
                  setValidationMessage(null);
                }
              }}
              placeholder="Ask about risk, markets, or platform health…"
              placeholderTextColor={COLORS.textMuted}
              style={styles.input}
              multiline
              maxLength={4096}
              editable={!isSending}
              returnKeyType="send"
              submitBehavior="submit"
              onSubmitEditing={() => void sendMessage()}
              accessibilityLabel="Message the HOPEFX AI assistant"
              accessibilityHint="Your question is sent to the authenticated assistant. Chat actions are read-only."
              testID="assistant-chat-composer"
            />
            {isSending ? (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Stop assistant response"
                accessibilityHint="Stops this stream and keeps any partial text marked incomplete."
                testID="assistant-stop-button"
                onPress={stopResponse}
                style={[styles.actionButton, styles.stopButton]}
              >
                <Ionicons name="stop" size={19} color={COLORS.white} />
              </Pressable>
            ) : (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Send question"
                accessibilityHint="Sends a read-only assistant question."
                testID="assistant-send-button"
                disabled={isSending}
                onPress={() => void sendMessage()}
                style={[styles.actionButton, sendEmpty && styles.actionDisabled]}
              >
                <Ionicons name="arrow-up" size={21} color={sendEmpty ? COLORS.textMuted : COLORS.background} />
              </Pressable>
            )}
          </View>
          <Text style={styles.composerFootnote}>
            {draft.length}/4,096 · Verify important figures against their source timestamp.
          </Text>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: COLORS.background },
  container: { flex: 1, backgroundColor: COLORS.background },
  header: {
    minHeight: 62,
    paddingHorizontal: SPACING.md,
    flexDirection: 'row',
    alignItems: 'center',
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
  },
  backButton: {
    width: 48,
    height: 48,
    alignItems: 'flex-start',
    justifyContent: 'center',
  },
  headerCopy: { flex: 1 },
  headerTitle: { ...TEXT.h3, color: COLORS.text },
  headerSubtitle: { ...TEXT.caption, color: COLORS.textMuted, marginTop: 2 },
  readOnlyChip: {
    minHeight: 28,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 9,
    borderRadius: RADIUS.full,
    borderWidth: 1,
    borderColor: COLORS.borderAccent,
    backgroundColor: COLORS.accentGlow,
  },
  readOnlyText: { color: COLORS.accent, fontSize: 9, fontWeight: '800', letterSpacing: 0.7 },
  securityNote: {
    marginHorizontal: SPACING.md,
    marginTop: SPACING.sm,
    paddingVertical: 9,
    paddingHorizontal: 11,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    borderColor: COLORS.border,
    backgroundColor: COLORS.surface,
    flexDirection: 'row',
    alignItems: 'center',
    gap: SPACING.sm,
  },
  securityText: { flex: 1, color: COLORS.textSecondary, fontSize: 11, lineHeight: 16 },
  messageList: { paddingHorizontal: SPACING.md, paddingTop: SPACING.md, paddingBottom: SPACING.md },
  emptyList: { flexGrow: 1, justifyContent: 'center' },
  emptyState: { paddingBottom: SPACING.md },
  heroMark: {
    width: 54,
    height: 54,
    borderRadius: 18,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: COLORS.accentGlow,
    borderWidth: 1,
    borderColor: COLORS.borderAccent,
    marginBottom: SPACING.md,
  },
  emptyTitle: { ...TEXT.h2, color: COLORS.text, marginBottom: SPACING.xs },
  emptyBody: { ...TEXT.bodySM, color: COLORS.textSecondary, lineHeight: 20, maxWidth: 430 },
  capabilityNote: {
    marginTop: SPACING.md,
    padding: SPACING.sm + 2,
    borderRadius: RADIUS.md,
    flexDirection: 'row',
    alignItems: 'center',
    gap: SPACING.sm,
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  capabilityText: { flex: 1, color: COLORS.textSecondary, fontSize: 12, lineHeight: 17 },
  quickTitle: { ...TEXT.label, color: COLORS.textMuted, marginTop: SPACING.lg, marginBottom: SPACING.sm },
  quickPrompts: { gap: SPACING.sm },
  quickPrompt: {
    minHeight: 46,
    paddingVertical: SPACING.sm,
    paddingHorizontal: SPACING.md,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    borderColor: COLORS.border,
    backgroundColor: COLORS.surface,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: SPACING.sm,
  },
  quickPromptText: { flex: 1, color: COLORS.text, fontSize: 13, fontWeight: '600' },
  localPrivacyNote: { ...TEXT.caption, color: COLORS.textMuted, marginTop: SPACING.md },
  userRow: { alignItems: 'flex-end', marginBottom: SPACING.md },
  userBubble: {
    maxWidth: '88%',
    backgroundColor: COLORS.surfaceHigh,
    borderWidth: 1,
    borderColor: COLORS.borderBright,
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm + 3,
    borderRadius: RADIUS.xl,
    borderBottomRightRadius: RADIUS.xs,
  },
  userText: { color: COLORS.text, fontSize: 14, lineHeight: 21 },
  assistantRow: { flexDirection: 'row', alignItems: 'flex-start', gap: SPACING.sm, marginBottom: SPACING.md },
  assistantMark: {
    width: 28,
    height: 28,
    marginTop: 3,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: COLORS.accentGlow,
  },
  assistantColumn: { flex: 1, minWidth: 0 },
  assistantBubble: {
    maxWidth: '100%',
    padding: SPACING.md,
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: RADIUS.xl,
    borderTopLeftRadius: RADIUS.xs,
  },
  assistantText: { color: COLORS.text, fontSize: 14, lineHeight: 21 },
  thinkingRow: { flexDirection: 'row', alignItems: 'center', gap: SPACING.sm },
  thinkingText: { color: COLORS.textSecondary, fontSize: 13 },
  streamingCaption: { flexDirection: 'row', alignItems: 'center', gap: 7, marginTop: SPACING.sm },
  captionText: { color: COLORS.textMuted, fontSize: 10 },
  stateNotice: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 7,
    marginTop: SPACING.sm,
    paddingTop: SPACING.sm,
    borderTopWidth: 1,
    borderTopColor: COLORS.border,
  },
  warningText: { flex: 1, color: COLORS.warning, fontSize: 11, lineHeight: 16 },
  metadataBlock: { marginTop: SPACING.md, paddingTop: SPACING.sm, borderTopWidth: 1, borderTopColor: COLORS.border },
  metadataHeading: { gap: 4 },
  sourceTitle: { color: COLORS.textSecondary, fontSize: 11, fontWeight: '700' },
  groundedLabel: { color: COLORS.textMuted, fontSize: 9, fontWeight: '700', letterSpacing: 0.4 },
  noticeBox: {
    flexDirection: 'row',
    gap: 6,
    marginTop: SPACING.sm,
    padding: SPACING.sm,
    backgroundColor: COLORS.infoDim,
    borderRadius: RADIUS.sm,
  },
  noticeText: { flex: 1, color: COLORS.textSecondary, fontSize: 11, lineHeight: 16 },
  evidenceBlock: { marginTop: SPACING.sm },
  evidenceTitle: { color: COLORS.textMuted, fontSize: 10, fontWeight: '800', letterSpacing: 0.5, marginBottom: 5 },
  evidenceRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 5, borderTopWidth: 1, borderTopColor: COLORS.border },
  evidenceDot: { width: 6, height: 6, borderRadius: 3 },
  evidenceCopy: { flex: 1 },
  evidenceName: { color: COLORS.textSecondary, fontSize: 11, fontWeight: '600', textTransform: 'capitalize' },
  evidenceFreshness: { color: COLORS.textMuted, fontSize: 10, marginTop: 2 },
  evidenceStatus: { fontSize: 9, fontWeight: '800', letterSpacing: 0.4 },
  evidenceOmitted: { color: COLORS.textMuted, fontSize: 10, marginTop: 5 },
  retryButton: {
    alignSelf: 'flex-start',
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 7,
    marginTop: SPACING.sm,
    paddingHorizontal: SPACING.md,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    borderColor: COLORS.borderAccent,
    backgroundColor: COLORS.accentGlow,
  },
  retryText: { color: COLORS.accent, fontSize: 12, fontWeight: '700' },
  retryNotice: { color: COLORS.textMuted, fontSize: 10, lineHeight: 15, marginTop: 6 },
  historyNotice: { color: COLORS.textMuted, fontSize: 10, lineHeight: 15, marginBottom: SPACING.sm },
  latestButton: { minHeight: 48, alignItems: 'center', justifyContent: 'center', borderTopWidth: 1, borderTopColor: COLORS.border, backgroundColor: COLORS.surface },
  latestButtonText: { color: COLORS.accent, fontSize: 12, fontWeight: '700' },
  composerWrap: { paddingHorizontal: SPACING.md, paddingTop: SPACING.sm, paddingBottom: SPACING.xs, borderTopWidth: 1, borderTopColor: COLORS.border, backgroundColor: COLORS.background },
  validationText: { color: COLORS.warning, fontSize: 11, marginBottom: SPACING.xs, paddingHorizontal: 2 },
  composer: {
    minHeight: 54,
    maxHeight: 136,
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: SPACING.sm,
    padding: 6,
    borderRadius: RADIUS.xl,
    borderWidth: 1,
    borderColor: COLORS.borderBright,
    backgroundColor: COLORS.surface,
  },
  input: { flex: 1, maxHeight: 118, minHeight: 40, paddingHorizontal: 10, paddingTop: 10, paddingBottom: 8, color: COLORS.text, fontSize: 14, lineHeight: 20 },
  actionButton: { width: 48, height: 48, borderRadius: RADIUS.full, alignItems: 'center', justifyContent: 'center', backgroundColor: COLORS.accent },
  stopButton: { backgroundColor: COLORS.danger },
  actionDisabled: { backgroundColor: COLORS.surfaceHigh },
  composerFootnote: { color: COLORS.textMuted, fontSize: 9, textAlign: 'center', marginTop: 5 },
});
