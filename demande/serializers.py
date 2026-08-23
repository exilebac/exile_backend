from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import Demande

User = get_user_model()


class DemandeSerializer(serializers.ModelSerializer):
    sender = serializers.CharField(source='sender.username', read_only=True)
    sender_full_name = serializers.SerializerMethodField()
    receiver = serializers.CharField()
    receiver_full_name = serializers.SerializerMethodField()

    class Meta:
        model = Demande
        fields = [
            'id', 'sender', 'sender_full_name',
            'receiver', 'receiver_full_name',
            'message', 'status', 'created_at',
        ]

    def get_sender_full_name(self, obj):
        return obj.sender.get_full_name() or obj.sender.username

    def get_receiver_full_name(self, obj):
        return obj.receiver.get_full_name() or obj.receiver.username

    def validate_receiver(self, value):
        try:
            receiver = User.objects.get(username=value)
        except User.DoesNotExist:
            raise serializers.ValidationError("Utilisateur introuvable.")

        request = self.context.get('request')
        if request and request.user == receiver:
            raise serializers.ValidationError("Vous ne pouvez pas vous envoyer une demande.")

        return receiver

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['receiver'] = instance.receiver.username
        return data
