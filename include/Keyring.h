#pragma once
#include <QObject>
#include <qt6keychain/keychain.h>
using namespace Qt::StringLiterals;

// based on https://github.com/frankosterfeld/qtkeychain/blob/main/TestAppExample/keychainclass.h
class Keyring : public QObject {
	Q_OBJECT
public:
	explicit Keyring(QObject *parent = nullptr);

public slots:
	Q_INVOKABLE void writeKey(const QString &password, const QString &key);
	Q_INVOKABLE void deleteKey(const QString &key);
	Q_INVOKABLE void readKey(const QString &key);

signals:
	void keyStored(const QString &key);
	void keyRead(const QString &key, const QString password);
	void keyDeleted(const QString &key);
	void error(const QString &error);
};
