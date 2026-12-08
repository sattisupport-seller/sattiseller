import { Linking, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Download } from 'lucide-react-native';

import { Button } from '@/components/ui/Button';
import { Txt } from '@/components/ui/Text';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { iconSize, sizes } from '@/theme/tokens';
import { FormScroll } from '@/components/ui/Overlays';

// Экран «Обновите приложение» (docs/spec.md, раздел 4.6 и 12.24).
export default function UpdateRequired() {
  const { t } = useI18n();
  const { colors, spacing } = useTheme();
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <FormScroll gap={spacing.lg} center>
        <View style={{ width: sizes.avatarLg, height: sizes.avatarLg, borderRadius: sizes.avatarLg / 2, backgroundColor: colors.primarySoft, alignItems: 'center', justifyContent: 'center' }}>
          <Download size={iconSize.xl} color={colors.onPrimarySoft} />
        </View>
        <Txt variant="title2" align="center">{t('update.title')}</Txt>
        <Txt variant="body" tone="secondary" align="center">{t('update.body')}</Txt>
        <Button title={t('update.button')} onPress={() => Linking.openURL('https://apps.apple.com/')} fullWidth />
      </FormScroll>
    </SafeAreaView>
  );
}
