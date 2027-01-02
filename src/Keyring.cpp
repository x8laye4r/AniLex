#include "Keyring.h"

// based on https://github.com/frankosterfeld/qtkeychain/blob/main/TestAppExample/keychainclass.cpp

static const QString SERVICE = "keychain.x8laye4r.anilex.net"_L1;

Keyring::Keyring(QObject *parent) : QObject(parent) {
}

void Keyring::writeKey(const QString &password, const QString &key) {
	auto writeCredentialJob = new QKeychain::WritePasswordJob(SERVICE);
	writeCredentialJob->setAutoDelete(true);
	writeCredentialJob->setKey(key);
	writeCredentialJob->setTextData(password);

	connect(writeCredentialJob, &QKeychain::WritePasswordJob::finished, this,
		[this, key](QKeychain::Job *job) {
			auto j = static_cast<QKeychain::WritePasswordJob *>(job);
			if (j->error() == QKeychain::Error::NoError) {
				emit keyStored(key);
			} else {
				emit error(tr("Write key failed: %1").arg(j->errorString()));
			}
		});

	writeCredentialJob->start();
}

void Keyring::deleteKey(const QString &key) {
	auto deleteCredentialJob = new QKeychain::DeletePasswordJob(SERVICE);
	deleteCredentialJob->setAutoDelete(true);
	deleteCredentialJob->setKey(key);

	connect(deleteCredentialJob, &QKeychain::DeletePasswordJob::finished, this,
		[this, key](QKeychain::Job *job) {
			auto j = static_cast<QKeychain::DeletePasswordJob *>(job);
			if (j->error() == QKeychain::Error::NoError) {
				emit keyDeleted(key);
			} else {
				emit error(tr("Delete key failed: %1").arg(j->errorString()));
			}
		});

	deleteCredentialJob->start();
}

void Keyring::readKey(const QString &key) {
	auto readCredentialJob = new QKeychain::ReadPasswordJob(SERVICE);
	readCredentialJob->setAutoDelete(true);
	readCredentialJob->setKey(key);

	connect(readCredentialJob, &QKeychain::ReadPasswordJob::finished, this,
		[this, key](QKeychain::Job *job) {
			auto j = static_cast<QKeychain::ReadPasswordJob *>(job);
			if (j->error() == QKeychain::Error::NoError) {
				emit keyRead(key, j->textData());
			} else {
				emit error(tr("Read key failed: %1").arg(j->errorString()));
			}
		});

	readCredentialJob->start();
}
