#include <QApplication>
#include <QTranslator>
#include <QLocale>
#include <QFile>
#include <QDebug>
#include <QString>
#include <QWidget>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>
#include "generated/operations/GetMediaDetailsQuery.h"
#include "Version.h"

using namespace Qt::StringLiterals;


static void anilexLogHandler(QtMsgType type, const QMessageLogContext &context, const QString &msg) {
  QString timeStr = QDateTime::currentDateTime().toString("yyyy-MM-dd hh:mm:ss.zzz"_L1);
  QString levelText;

  switch (type) {
    case QtDebugMsg: levelText = "DEBUG"_L1; break;
    case QtInfoMsg: levelText = "INFO"_L1; break;
    case QtWarningMsg: levelText = "WARNING"_L1; break;
    case QtCriticalMsg: levelText = "CRITICAL"_L1; break;
    case QtFatalMsg: levelText = "FATAL"_L1; break;
  }

  QString file = context.file ? QString::fromUtf8(context.file) : "Unknown"_L1;
  QString function = context.function ? QString::fromUtf8(context.function) : "Unknown"_L1;

  const QString logLine = QString::fromLatin1("[%1] [%2] %3 (%4:%5, %6)\n")
                                  .arg(timeStr, levelText, msg, file,
                                    QString::number(context.line), function);

  QFile logFile("anilex.log"_L1);
  if (logFile.open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
    QTextStream out(&logFile);
    out << logLine;
  }

  fprintf(stderr, "%s", logLine.toLocal8Bit().constData());
  fflush(stderr);

  if (type == QtFatalMsg) {
    abort();
  }
}

void fetchMedia(
  QNetworkAccessManager &manager,
  int mediaId,
  std::function<void(graphql::operations::GetMediaDetailsQuery::Response)> onFinished
) {
  using Response = graphql::operations::GetMediaDetailsQuery::Response;

  graphql::operations::GetMediaDetailsQuery operation;
  operation.variables.id = mediaId;

  QNetworkRequest request(QUrl("https://graphql.anilist.co"_L1));
  request.setHeader(
        QNetworkRequest::ContentTypeHeader,
        "application/json"_L1
    );
  request.setRawHeader("Accept", "application/json");

  QNetworkReply *reply = manager.post(
    request,
    operation.toRequestBodyBytes()
  );

  QObject::connect(reply, &QNetworkReply::finished, reply, [reply, onFinished = std::move(onFinished)]() {
            const QByteArray payload = reply->readAll();
            const int httpStatus =
                reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();

            Response response = Response::fromJson(payload);

            if (reply->error() != QNetworkReply::NoError) {
                qWarning() << "Network error:" << reply->errorString();
            }

            if (!response.parseError.isEmpty()) {
                qWarning() << "JSON parse error:" << response.parseError
                           << "HTTP status:" << httpStatus;
            }

            if (!response.errors.isEmpty()) {
                for (const graphql::Error& error : response.errors) {
                    qWarning() << "GraphQL error:" << error.message
                               << "code:" << error.extensions
                                                  .value(QStringLiteral("code"))
                                                  .toString();
                }
            }

            onFinished(std::move(response));
            reply->deleteLater();
        }
    );

}

int main(int argc, char *argv[]) {
  QApplication app(argc, argv);
  QApplication::setApplicationName(QStringLiteral("AniLex"));
  QApplication::setApplicationVersion(QStringLiteral(PROJECT_VERSION_STRING));
  QApplication::setApplicationName("AniLex"_L1);
  QApplication::setApplicationVersion("0.0.1"_L1);

  qInstallMessageHandler(anilexLogHandler);

  QTranslator translator;
  if (translator.load(QLocale::system(), "anilex"_L1, "_"_L1, ":/i18n"_L1)) {
    qInfo() << "Loaded translation:" << translator.filePath();
    QApplication::installTranslator(&translator);
  } else {
    qWarning() << "Failed to load translation" << translator.filePath();
  }


  // make a test request
  QNetworkAccessManager manager;
  fetchMedia(manager, 149939, [](auto response) {
        if (response.hasErrors()) {
            return;
        }

        if (!response.data || !response.data->media) {
            qWarning() << "No media in response";
            return;
        }

        const auto& media = *response.data->media;

        qDebug() << "id:" << media.id;

        if (media.title && media.title->userPreferred) {
            qDebug() << "title:" << *media.title->userPreferred;
        }
    });



  QWidget window;
  window.show();

  return QApplication::exec();
}