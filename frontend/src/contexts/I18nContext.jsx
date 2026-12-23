import { createContext, useCallback, useContext, useEffect, useMemo } from 'react';
import { useConfigStore } from '../store/configStore.js';

const I18nContext = createContext();

export const I18nProvider = ({ children }) => {
  const language = useConfigStore(state => state.configData?.language);
  const updateConfigData = useConfigStore(state => state.updateConfigData);

  const isDemo =
    window.location.hostname.endsWith(".github.io") ||
    window.location.search.includes("demo=true") ||
    import.meta.env.VITE_DEMO === "true" ||
    import.meta.env.VITE_DEMO_MODE === "true";

  const lang = language || (isDemo ? 'en' : 'zh');

  useEffect(() => {
    if (lang) {
      localStorage.setItem("whisperme_language", lang);
    }
  }, [lang]);

  const setLang = useCallback((newLang) => {
    updateConfigData({ language: newLang });
  }, [updateConfigData]);

  const t = useCallback((zhText, enText) => {
    return lang?.startsWith('en') ? (enText || zhText) : zhText;
  }, [lang]);

  const value = useMemo(() => ({ lang, setLang, t }), [lang, setLang, t]);

  return (
    <I18nContext.Provider value={value}>
      {children}
    </I18nContext.Provider>
  );
};

export const useTranslation = () => {
  const context = useContext(I18nContext);
  if (!context) {
    throw new Error('useTranslation must be used within an I18nProvider');
  }
  return context;
};
