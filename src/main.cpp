#include <QApplication>
#include <QTranslator>
#include <QLocale>
#include <QDateTime>
#include <QFile>
#include <QDebug>
#include <QWidget>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>
#include "generated/GraphQL.h" // all needed graphql operations
#include "generated/operations/GetMediaDetailsQuery.h"
#include "Version.h"


static void anilexLogHandler(QtMsgType type, const QMessageLogContext &context, const QString &msg) {
  QString timeStr = QDateTime::currentDateTime().toString("yyyy-MM-dd hh:mm:ss.zzz");
  QString levelText;

  switch (type) {
    case QtDebugMsg: levelText = "DEBUG"; break;
    case QtInfoMsg: levelText = "INFO"; break;
    case QtWarningMsg: levelText = "WARNING"; break;
    case QtCriticalMsg: levelText = "CRITICAL"; break;
    case QtFatalMsg: levelText = "FATAL"; break;
  }

  QString file = context.file ? QString(context.file) : "Unknown";
  QString function = context.function ? QString(context.function) : "Unknown";

  const QString logLine = QString("[%1] [%2] %3 (%4:%5, %6)\n")
                                  .arg(timeStr, levelText, msg, file,
                                    QString::number(context.line), function);

  QFile logFile("anilex.log");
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

  QNetworkRequest request(QUrl(QStringLiteral("https://graphql.anilist.co")));
  request.setHeader(
        QNetworkRequest::ContentTypeHeader,
        QStringLiteral("application/json")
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

  qInstallMessageHandler(anilexLogHandler);

  QTranslator translator;
  if (translator.load(QLocale::system(), "anilex", "_", ":/i18n")) {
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