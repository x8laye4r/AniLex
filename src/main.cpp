#include <QApplication>
#include <QTranslator>
#include <QLocale>
#include <QDebug>
#include <QString>
#include <QWidget>
#include <QPushButton>
#include <QSizePolicy>
#include <QHBoxLayout>

#include "Keyring.h"
#include "Version.h"
#include "auth/AniListAuthService.h"
#include "auth/AuthController.h"
#include "auth/OAuthCallbackServer.h"
using namespace Qt::StringLiterals;

int main(int argc, char *argv[]) {
  QApplication app(argc, argv);
  QApplication::setApplicationName("AniLex"_L1);
  QApplication::setApplicationVersion(PROJECT_VERSION_STRING);

  qSetMessagePattern("[%{time dd-MM-yyyy hh:mm:ss.zzz}] [%{type}] %{message} (%{file}:%{line}, %{function})"_L1);

  QTranslator translator;
  if (translator.load(QLocale::system(), "anilex"_L1, "_"_L1, ":/i18n"_L1)) {
    qInfo() << "Loaded translation:" << translator.filePath();
    QApplication::installTranslator(&translator);
  } else {
    qWarning() << "Failed to load translation" << translator.filePath();
  }

  QWidget window;
  window.show();

  return QApplication::exec();
}