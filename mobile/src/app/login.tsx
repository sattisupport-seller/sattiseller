import * as AppleAuthentication from 'expo-apple-authentication';
import * as Crypto from 'expo-crypto';
import { useRouter } from 'expo-router';
import * as Google from 'expo-auth-session/providers/google';
import * as WebBrowser from 'expo-web-browser';
import { useEffect, useState } from 'react';
import { Linking, Platform, Pressable, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { apiErrorText } from '@/api/errorText';

import { useAppConfig } from '@/api/hooks';
import { Button } from '@/components/ui/Button';
import { TextField } from '@/components/ui/Inputs';
import { Txt } from '@/components/ui/Text';
import { ApiError, } from '@/api/client';
import { useSession } from '@/session/SessionProvider';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { sizes } from '@/theme/tokens';
import { FormScroll } from '@/components/ui/Overlays';
import { loginMethods } from '@/lib/loginMethods';

WebBrowser.maybeCompleteAuthSession();

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
// Вход по коду на почту — только для разработки и тестов (ADR-0004). В сборке для магазинов выключен.
const EMAIL_LOGIN = process.env.EXPO_PUBLIC_EMAIL_LOGIN === '1';
const GOOGLE_IOS = process.env.EXPO_PUBLIC_GOOGLE_CLIENT_ID_IOS;
const GOOGLE_ANDROID = process.env.EXPO_PUBLIC_GOOGLE_CLIENT_ID_ANDROID;
const GOOGLE_WEB = process.env.EXPO_PUBLIC_GOOGLE_CLIENT_ID_WEB;
const GOOGLE_IDS = { ios: GOOGLE_IOS, android: GOOGLE_ANDROID, web: GOOGLE_WEB };

// Хук Google выбрасывает ошибку без идентификатора клиента для платформы (QA: из-за этого падал весь экран входа),
// поэтому он вызывается только в этом компоненте и только когда идентификаторы заданы.
function GoogleSignInButton({ disabled, onIdToken }: { disabled: boolean; onIdToken: (token: string) => void }) {
  const { t } = useI18n();
  const [request, response, prompt] = Google.useIdTokenAuthRequest({
    iosClientId: GOOGLE_IOS,
    androidClientId: GOOGLE_ANDROID,
    webClientId: GOOGLE_WEB,
  });

  useEffect(() => {
    if (response?.type !== 'success') return;
    const idToken = response.params.id_token;
    if (idToken) onIdToken(idToken);
  }, [response, onIdToken]);

  return (
    <Button
      title={t('login.withGoogle')}
      variant="secondary"
      onPress={() => { void prompt(); }}
      disabled={disabled || !request}
      fullWidth
    />
  );
}

export default function Login() {
  const router = useRouter();
  const { t } = useI18n();
  const { spacing, colors } = useTheme();
  const { requestCode, signInWithIdToken } = useSession();
  const [email, setEmail] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [appleAvailable, setAppleAvailable] = useState(false);
  // 1.19: галочка условий и политики — по умолчанию не отмечена; без неё вход не выполняется
  const [accepted, setAccepted] = useState(false);
  const config = useAppConfig();
  const methods = loginMethods(Platform.OS, GOOGLE_IDS, appleAvailable, EMAIL_LOGIN);

  useEffect(() => {
    if (Platform.OS !== 'ios') return;
    AppleAuthentication.isAvailableAsync().then(setAppleAvailable).catch(() => setAppleAvailable(false));
  }, []);

  const finishSocial = async (provider: 'apple' | 'google', idToken: string, nonce?: string) => {
    setError(null);
    setBusy(true);
    try {
      await signInWithIdToken(provider, idToken, nonce, accepted);
      router.replace('/');
    } catch (e) {
      setError(e instanceof ApiError ? apiErrorText(e, t) : t('login.socialFailed'));
    } finally {
      setBusy(false);
    }
  };

  const signInApple = async () => {
    if (!accepted) {
      setError(t('login.acceptFirst'));
      return;
    }
    setError(null);
    setBusy(true);
    try {
      // Nonce: Apple получает SHA-256, сервер сравнивает с исходным значением (social_auth.py).
      const raw = Crypto.randomUUID();
      const hashed = await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, raw);
      const cred = await AppleAuthentication.signInAsync({
        requestedScopes: [AppleAuthentication.AppleAuthenticationScope.EMAIL],
        nonce: hashed,
      });
      if (!cred.identityToken) throw new Error('no-token');
      // 3.3: authorizationCode — сервер обменяет его на refresh token, чтобы отозвать при удалении аккаунта
      await signInWithIdToken('apple', cred.identityToken, raw, accepted, cred.authorizationCode ?? undefined);
      router.replace('/');
    } catch (e) {
      // Отмена пользователем — не ошибка.
      const code = (e as { code?: string }).code;
      if (code !== 'ERR_REQUEST_CANCELED') setError(e instanceof ApiError ? apiErrorText(e, t) : t('login.socialFailed'));
    } finally {
      setBusy(false);
    }
  };

  const submit = async () => {
    if (!accepted) {
      setError(t('login.acceptFirst'));
      return;
    }
    const value = email.trim().toLowerCase();
    if (!EMAIL_RE.test(value)) {
      setError(t('login.errEmail'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await requestCode(value);
      router.push({ pathname: '/code', params: { email: value, accepted: '1' } });
    } catch (e) {
      if (e instanceof ApiError && e.status === 429) setError(t('login.tooMany'));
      else setError(apiErrorText(e, t));
    } finally {
      setBusy(false);
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }} edges={['bottom']}>
      <FormScroll gap={spacing.lg}>
        {error ? <Txt variant="footnote" tone="danger">{error}</Txt> : null}

        <View style={{ marginTop: 'auto', gap: spacing.md }}>
          <Pressable
            accessibilityRole="checkbox"
            accessibilityState={{ checked: accepted }}
            accessibilityLabel={t('login.acceptLabel')}
            onPress={() => { setAccepted((v) => !v); setError(null); }}
            style={{ flexDirection: 'row', gap: spacing.sm, alignItems: 'center', minHeight: sizes.touchAndroid }}
          >
            <Txt variant="title2" tone={accepted ? 'primaryText' : 'secondary'}>{accepted ? '☑' : '☐'}</Txt>
            <Txt variant="footnote" style={{ flex: 1 }}>{t('login.acceptLabel')}</Txt>
          </Pressable>
          {/* К-24: согласие на ИИ входит в эту галочку — отдельной строкой рядом с ней (Apple 5.1.2(i)) */}
          <Txt variant="footnote" tone="secondary">{t('login.aiNote')}</Txt>
          <View style={{ flexDirection: 'row', gap: spacing.md, flexWrap: 'wrap' }}>
            <Pressable accessibilityRole="link" onPress={() => config.data && Linking.openURL(config.data.privacy_url)}>
              <Txt variant="footnote" tone="secondary">{t('login.privacyLink')}</Txt>
            </Pressable>
            <Pressable accessibilityRole="link" onPress={() => config.data && Linking.openURL(config.data.terms_url)}>
              <Txt variant="footnote" tone="secondary">{t('login.termsLink')}</Txt>
            </Pressable>
          </View>

          {methods.apple ? (
            <AppleAuthentication.AppleAuthenticationButton
              buttonType={AppleAuthentication.AppleAuthenticationButtonType.SIGN_IN}
              buttonStyle={AppleAuthentication.AppleAuthenticationButtonStyle.BLACK}
              cornerRadius={12}
              style={{ minHeight: sizes.buttonL, width: '100%' }}
              onPress={signInApple}
            />
          ) : null}

          {/* К-26: вход Apple есть только на iPhone — с Android тот же аккаунт открывается через Google */}
          {Platform.OS === 'ios' && methods.google ? (
            <Txt variant="footnote" tone="secondary" align="center">{t('login.androidHint')}</Txt>
          ) : null}

          {methods.google ? (
            <GoogleSignInButton
              disabled={busy || !accepted}
              onIdToken={(token) => { void finishSocial('google', token); }}
            />
          ) : null}

          {/* Б-7: ни одного способа входа (нет ключа Google для этой платформы, Apple нет, почта выключена) */}
          {methods.none ? (
            <View testID="login-no-method" style={{ gap: spacing.xs, padding: spacing.md, borderRadius: 12, backgroundColor: colors.surface }}>
              <Txt variant="headline">{t('login.noMethodTitle')}</Txt>
              <Txt variant="footnote" tone="secondary">
                {Platform.OS === 'android' ? t('login.noMethodAndroid') : t('login.noMethodBody')}
              </Txt>
            </View>
          ) : null}

          {methods.email ? (
            <>
              <TextField
                label={t('login.emailLabel')}
                value={email}
                onChangeText={(v) => {
                  setEmail(v);
                  setError(null);
                }}
                placeholder={t('login.emailPlaceholder')}
                keyboardType="email-address"
                returnKeyType="done"
                onSubmitEditing={submit}
                testID="email-input"
              />
              <Txt variant="footnote" tone="tertiary">{t('login.orEmail')}</Txt>
              <Button title={t('login.getCode')} onPress={submit} loading={busy} disabled={!email} fullWidth />
            </>
          ) : null}

          <Txt variant="footnote" tone="tertiary" align="center">{t('welcome.independent')}</Txt>
        </View>
      </FormScroll>
    </SafeAreaView>
  );
}
